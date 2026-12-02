"""Start the real migrated API in an isolated test directory with a test-only LLM."""
import json
import os
import sys
import tempfile
from pathlib import Path

import uvicorn
from alembic import command
from alembic.config import Config

root = Path(__file__).resolve().parents[2]
backend = root / "backend"
sys.path.insert(0, str(backend))


def run():
    parent = root / ".cache" / "browser-tests"
    parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=parent) as directory:
        os.environ.update(
            DATABASE_URL=f"sqlite:///{directory}/db.sqlite",
            STORAGE_DIR=directory,
            DEMO_DIR=str(root / "demo_data" / "documents"),
            EMBEDDING_PROVIDER="hash",
        )
        os.chdir(backend)
        command.upgrade(Config("alembic.ini"), "head")
        from app.llm import ProviderError, Reply, get_llm
        from app.main import app

        class TestLLM:
            model = "browser-test"

            def complete(self, question, hits):
                if question == "Test unavailable hopit":
                    raise ProviderError("test outage")
                if question == "What programming languages does hopit use?":
                    for index, hit in enumerate(hits, 1):
                        if "C++" in hit.text and "written in" in hit.text:
                            start = hit.text.index("written in")
                            end = hit.text.index("C++", start) + 3
                            quote = hit.text[start:end]
                            return Reply(json.dumps({"status": "answered", "claims": [{
                                "text": "The package uses R and C++.",
                                "evidence": [{"source": index, "quote": quote}],
                            }]}))
                return Reply('{"status":"insufficient","claims":[]}')

        app.dependency_overrides[get_llm] = TestLLM
        uvicorn.run(app, host="127.0.0.1", port=18765)


if __name__ == "__main__":
    run()
