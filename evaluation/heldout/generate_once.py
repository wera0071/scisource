"""One local MLX server per run. Requires the existing weights and local MLX environment."""
import argparse
import json
import os
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import psutil
from sqlalchemy import select

from app.answers import ask_question
from app.db import Document, SessionLocal
from app.llm import get_llm
from app.search import SearchRequest

BASE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=["1.5B", "7B"])
    parser.add_argument("weights", type=Path)
    parser.add_argument("mlx_python", type=Path)
    parser.add_argument("--port", type=int, default=18188)
    args = parser.parse_args()
    weights = args.weights.resolve()
    assert (weights / "model.safetensors").is_file()
    url = f"http://127.0.0.1:{args.port}/v1"
    os.environ.update(LLM_BASE_URL=url, LLM_MODEL=str(weights), LLM_TEMPERATURE="0",
                      LLM_MAX_TOKENS="850", LLM_TIMEOUT_SECONDS="120", LLM_ANSWER_STYLE="extractive",
                      HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    items = json.loads((BASE / "items.json").read_text())
    target = BASE / "results" / f"qwen-{args.model}.jsonl"
    with target.open("x") as out, tempfile.TemporaryFile() as logs, SessionLocal() as db:
        names = {d.id: Path(d.original_name).stem for d in db.scalars(select(Document))}
        start = time.perf_counter()
        proc = subprocess.Popen([str(args.mlx_python), "-m", "mlx_lm.server", "--model", str(weights),
                                 "--port", str(args.port)], stdout=logs, stderr=logs)
        peak = [0]
        stop = threading.Event()

        def sample():
            server = psutil.Process(proc.pid)
            while not stop.wait(.1):
                try:
                    peak[0] = max(peak[0], server.memory_info().rss)
                except psutil.NoSuchProcess:
                    return

        sampler = threading.Thread(target=sample)
        sampler.start()
        try:
            while True:
                if proc.poll() is not None or time.perf_counter() - start > 120:
                    raise RuntimeError("Local model server did not start")
                try:
                    with urllib.request.urlopen(url + "/models", timeout=1):
                        break
                except OSError:
                    time.sleep(.25)
            startup = time.perf_counter() - start
            provider = get_llm()
            # Keep raw completions for auditing validator failures without a second model call.
            raw_replies = []
            chat = provider._chat

            def recorded_chat(prompt):
                response = chat(prompt)
                raw_replies.append(response.content)
                return response

            provider._chat = recorded_chat
            for item in items:
                raw_replies.clear()
                reply = ask_question(db, SearchRequest(question=item["question"], mode="hybrid", limit=3), provider)
                citations = []
                for c in reply.citations:
                    citations.append(dict(**c.model_dump(), document=names[c.document_id], matches=any(
                        h.chunk_id == c.chunk_id and h.document_id == c.document_id and h.page == c.page
                        and c.quote in h.text for h in reply.results)))
                row = reply.model_dump(exclude={"citations", "results", "model"})
                row.update(id=item["id"], citations=citations, model=args.model, startup_s=startup,
                           raw_replies=raw_replies,
                           peak_server_rss_bytes=peak[0], model_bytes=sum(
                               p.stat().st_size for p in weights.iterdir() if p.is_file()),
                           hits=[dict(document=names[h.document_id], page=h.page, text=h.text) for h in reply.results])
                print(json.dumps(row, ensure_ascii=False), file=out, flush=True)
        finally:
            stop.set()
            sampler.join()
            proc.terminate()
            proc.wait(timeout=30)


if __name__ == "__main__":
    main()
