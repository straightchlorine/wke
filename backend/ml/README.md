# wke-ml

FastAPI inference service that wke-api calls over HTTP.

- `POST /v1/analyze` embeds passages with MiniLM, scores each against the lead, clusters them
  with KMeans and returns related-article edges. Vectors never leave the pod.
- `POST /v1/summarize` writes an abstractive summary with distilbart-cnn-6-6.
- `POST /v1/rate` rates 1 to 8 passages of one article from 0 to 3 with a local GGUF model.
- `GET /healthz` (weights resident), `GET /readyz` (warm-up done), `GET /metrics`.

## Models

| Model | Revision |
|---|---|
| `sentence-transformers/all-MiniLM-L6-v2` | `1110a243` |
| `sshleifer/distilbart-cnn-6-6` | `d2fde4ca` |
| `unsloth/gemma-4-E4B-it-GGUF` (Q4_K_M file) | `bfc15c38`, sha256 `85a896a0` |

All three are baked into the image. `--build-arg RATING_MODEL=without` leaves out the Gemma
file (about 5 GB).

## Rating

- Prompt is in `src/wke_ml/rating_prompt.json`. Model loads on first call.
- Route has its own inference slot, so the other two never wait behind it.
- 503 `rating_unavailable` when the model cannot be used: no file at
  `WKE_ML_RATING_MODEL_PATH`, `llama-cpp-python` not installed, or pod memory limit below
  `WKE_ML_RATING_REQUIRED_MEMORY_GIB`. 422 for a passage that does not fit the context.
- wke-api calls it only with `SELECTION_RATING` on (off by default) and accepts answers
  only from a file named `gemma-4-E4B-it-Q4_K_M.gguf`.
- `llama-cpp-python` is dependency group `rating`: `uv sync --group rating`.

## Environment variables

Every variable has a default.

| Var | Default | Meaning |
|---|---|---|
| `WKE_ML_BACKEND` | torch | `torch` (real) or `stub` (deterministic, no torch import) |
| `WKE_ML_EMBED_MODEL` / `_REVISION` | MiniLM-L6-v2 / 1110a243 | Embedding model and revision |
| `WKE_ML_SUMMARIZE_MODEL` / `_REVISION` | distilbart-cnn-6-6 / d2fde4ca | Summarizer and revision |
| `WKE_ML_MAX_INPUT_TOKENS` | 512 | Input truncation cap for summarization |
| `WKE_ML_OMP_NUM_THREADS` | 2 | Torch thread count |
| `WKE_ML_QUEUE_MAX_WAIT` | 4 | Max jobs waiting for the inference slot |
| `WKE_ML_STUCK_AFTER_SECONDS` | 300 | `/healthz` fails once a job holds the slot this long |
| `WKE_ML_RATING_MODEL_PATH` | empty | Rating model GGUF file; empty turns `/v1/rate` off |
| `WKE_ML_RATING_THREADS` | 2 | Rating model threads |
| `WKE_ML_RATING_N_CTX` | 8192 | Rating model context size |
| `WKE_ML_RATING_REQUIRED_MEMORY_GIB` | 10 | Pod memory limit required for rating; 0 turns the check off |
| `WKE_ML_KMEANS_SEED` | 42 | KMeans random seed |
| `WKE_ML_KMEANS_MAX_K` | 6 | Upper bound on cluster count |
| `WKE_ML_KMEANS_CHUNKS_PER_CLUSTER` | 6 | Bounds k against chunk count |
| `WKE_ML_EDGE_SIMILARITY_THRESHOLD` | 0.35 | Min cosine similarity for a related-lead edge |
| `WKE_ML_EDGE_TOP_N` | 2 | Max related edges kept |
| `WKE_ML_LOG_LEVEL` | INFO | Python logging level |
| `WKE_ML_LOG_FORMAT` | json | `json` or `console` |

## Run locally

```
docker compose -f docker-compose.dev.yml --profile ml up --build
```

Compose limits container memory to 3 GB and builds without the rating model.

On host, weights download once into the Hugging Face cache:

```
cd backend/ml && uv sync
uv run uvicorn wke_ml.main:app --host 0.0.0.0 --port 8000
```

`WKE_ML_BACKEND=stub` skips torch import and download.

## Test

```
cd backend/ml && uv run pytest
```

## Bench

`uv run python bench/bench.py`, from `backend/ml`, times distilbart-cnn-6-6 `generate()` on
fixed input, greedy against beam search, and prints one JSON line.
