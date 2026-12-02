# SciSource

[English](README.md) · [Русский](README.ru.md)

SciSource searches scientific papers in PDF format. Ask a question in English or Russian and follow the citations to the pages that support the answer. [Evaluation results](evaluation/heldout/README.md)

## Quick start with Docker Compose

Run these commands from the repository root. You need Docker with Compose v2 and a network connection to download the images, packages and model weights on first use.

```sh
cp .env.example .env
docker compose up --build -d
curl http://localhost:8080/api/ready
```

Wait for `{"status":"ready"}`, then open the [local library](http://localhost:8080). Uploading a PDF starts indexing in the background. The library shows each document’s status. Docker stores the PDFs, vectors and downloaded models in named volumes. To stop the service, run `docker compose down`.

To try the four JOSS papers, click **Загрузить коллекцию** (Load collection). Once their status reads **В поиске** (Indexed), open **Поиск** (Search) and ask **“Which plotting library does corner use?”** Follow a citation to open the PDF at the cited page.

## Architecture

```mermaid
flowchart LR
    UI[React and Vite] --> API[FastAPI]
    API --> DB[(PostgreSQL + pgvector)]
    API --> PDF[(PDF storage)]
    Worker[Background worker] --> PDF
    Worker --> Parser[PyMuPDF and FastEmbed]
    Parser --> DB
    API --> Retrieval[FTS, cosine similarity, RRF and reranking]
    Retrieval --> DB
    API --> LLM[OpenAI-compatible LLM]
```

The API and worker live in [backend/app](backend/app), and the web interface lives in [frontend/src](frontend/src). The [API reference](docs/api.md) covers request and response formats, errors and curl examples. See the [limitations](docs/limitations.md) for operational constraints and [SOURCES.md](demo_data/SOURCES.md) for the authors and licenses of the demo papers.

![SciSource library with four indexed papers](docs/interface.png)

![Extracted passages and PDF page numbers in the document view](evaluation/heldout/screens/chunks.png)

## Known limitations

PDFs need a text layer. Scans require external OCR, and columns, tables or formulas can disrupt reading order. A citation can point to an exact passage that answers a different question. The shared library is intended for trusted users, and the background worker supports a single backend process.

## Configuration

**Answer generation.** In `.env`, set `LLM_BASE_URL` to an OpenAI-compatible server URL including `/v1`, set `LLM_MODEL` to a model available on that server and provide `LLM_API_KEY` if required. The example configuration points to Ollama on the host computer. In the default `LLM_ANSWER_STYLE=extractive` mode, the model selects excerpts, then checks in a separate request whether they answer the question. The answer retains the language of the source. Set `LLM_ANSWER_STYLE=synthesis` for an answer in the model’s own words.

If you already have Ollama installed, use `ollama pull qwen2.5:7b` to download the model and make the server reachable from the backend container. After changing the settings, run `docker compose up -d backend`. If the LLM is offline, search still works and the question view shows the retrieved excerpts and the reason generation failed. The local encoder downloads its weights separately from the LLM.

**Search.** By default, FastEmbed runs a multilingual model locally and produces 384-dimensional vectors. To test the interface without downloading encoder weights, set `EMBEDDING_PROVIDER=hash` before the first upload. With `RERANKER=coverage`, the reranker scores short text windows by how many query terms they cover. Set `RERANKER=cross_encoder` to use the model named in `RERANKER_MODEL`. For upload limits, generation timeouts and other settings, see [.env.example](.env.example).

## Run locally without Docker

You need Python 3.12 and Node.js 22.12+ with npm. By default, the backend uses a SQLite file in the backend directory. To use PostgreSQL 16+, set `DATABASE_URL` in the form `postgresql+psycopg://user:password@localhost:5432/scisource` and give the database user permission to create the vector extension. For a local run, set variables in the process environment. The paths and hostnames in .env.example are for Compose.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-dev.txt
cd backend
../.venv/bin/alembic upgrade head
../.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, start Vite from the frontend directory.

```sh
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints, usually [localhost:5173](http://localhost:5173). Vite proxies `/api` requests to port 8000. The backend serves the [interactive API documentation](http://localhost:8000/docs).

## Tests and evaluation

```sh
(cd backend && ../.venv/bin/pytest -q && ../.venv/bin/ruff check app tests alembic)
(cd frontend && npm ci && npm run build)
(cd frontend && npx playwright install chromium --only-shell && npm run test:ui)
```

The backend and Playwright tests use isolated temporary document libraries and a test LLM adapter. To test PostgreSQL, point `E2E_POSTGRES_ADMIN_URL` and `TEST_SEARCH_POSTGRES_URL` at a test server with credentials that can create test databases. The live-model data, comparison of four search modes and examples of errors are in the [development evaluation report](evaluation/README.md).

**JOSS development set.** The 54 annotated questions were used during system fixes. Hybrid search with reranking reached Recall@5 of 0.979 and nDCG@10 of 0.910. Of the 16 answerable questions selected for the live Qwen 7B check, the service answered 8. All 9 citations pointed to retrieved excerpts. The six unanswerable questions produced four explicit refusals and two citation validation errors. The report includes the unsuccessful configurations. [Full development results](evaluation/README.md)

**Held-out evaluation.** A separate run covered three new papers and 60 questions held out from those fixes. In the agent-reviewed grading, Qwen 7B gave 13 fully correct answers to the 45 answerable questions, and Qwen 1.5B gave one. The report includes retrieval metrics, results from two local Qwen models, raw answers, error analysis and screenshots of the working interface. [Research release](evaluation/heldout/README.md)
