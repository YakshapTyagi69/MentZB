# MentZ — Phase 1 (backend)

An AI learning mentor built around **Goal → Assessment → Roadmap → Resource Discovery →
RAG-grounded Tutoring → Practice → Progress → Adaptation**. The differentiator is the
orchestration, the persistent learner memory, the RAG grounding and the adaptive
roadmap — not the model behind it.

Phase 1 delivers the complete backend: Docker + PostgreSQL/pgvector, the data models,
the seeder, the Learner Context & Memory layer, all four engines, the orchestrator and
every API route in the spec. The React frontend is Phase 2.

## Two run modes

Demo Mode and Real Mode **share interfaces and orchestration, not implementations**.
`EmbeddingProvider` and `LLMProvider` (`app/providers/base.py`) are the seam; everything
above them — retrieval, context assembly, adaptation, persistence and telemetry — is the
same code in both modes, while the provider internals are entirely different.

| | Demo Mode (default) | Real Mode |
|---|---|---|
| Embeddings | `local-hashing-v1`, a deterministic hashed bag-of-ngrams vectorizer, 1536-dim. **Not** a neural sentence-transformer and not MiniLM. | OpenAI-compatible embeddings endpoint (`text-embedding-3-small`, 1536-dim) |
| LLM | `local-corpus-v1`, extractive generation over the seeded corpus | OpenAI-compatible chat endpoint (`gpt-4o-mini` by default) |
| Credentials | none | `LLM_API_KEY` in `.env` |
| Network | never | required |

Demo Mode needs **zero external API keys**. It still needs Docker (or a local
PostgreSQL with pgvector) — "zero credentials", not "zero installation".

Retrieval rows are namespaced by embedding model, so switching modes never mixes vector
spaces; it just needs `python -m app.seed --reembed`.

## Run it

```bash
docker compose up --build     # api :8000, postgres :5433, redis :6380
```

That is the whole Demo Mode setup. **No `.env` file is required**: `docker-compose.yml`
declares no `env_file`, and every backend variable it sets falls back to the application
default in `app/config.py` (`MENTZ_MODE=demo`, local providers, no credentials). If a
`.env` exists at the repository root, Compose interpolates it, but a fresh checkout comes
up without one. `.env.example` is a Real Mode reference, not a prerequisite.

The API container runs `python -m app.seed --if-empty` before `uvicorn`, so the first
boot creates the schema, loads the skill/resource catalog, embeds the knowledge corpus
and creates a demo learner with a generated roadmap.

Check it:

```bash
curl localhost:8000/health
```

Demo credentials: `demo@mentz.dev` / `mentzdemo123`.

Without Docker (needs a reachable PostgreSQL 16 with the `vector` extension):

```bash
cd backend
pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg://mentz:mentz@localhost:5433/mentz
python -m app.seed
uvicorn app.main:app --reload
```

## API

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/signup`, `/api/auth/login` | JWT auth |
| GET | `/api/auth/me` | current user |
| POST | `/api/orchestrator/query` | single entrypoint: classify → dispatch → uniform envelope |
| POST | `/api/roadmaps/generate` | goal → Pydantic-validated DAG |
| GET | `/api/roadmaps/{id}` | roadmap with node status |
| POST | `/api/assessments/generate` | corpus-grounded quiz |
| POST | `/api/assessments/submit` | scoring + visible roadmap adaptation |
| POST | `/api/resources/recommend` | per-node resources, cached |
| GET | `/api/progress` | mastery, completion, history, notifications |
| GET | `/api/learner/context` | the shared context every engine reads |
| PATCH | `/api/learner/profile` | level / hours per week |
| GET | `/health` | mode, providers, corpus size, DB state |

The orchestrator envelope is `{engine, intent, intent_source, answer, data,
retrieved_chunks, context, adaptation, trace, latency_ms}`. `trace` is the Evaluator Mode
feed: it is recorded by the code that actually ran — stage names, real durations, real
chunk ids and real similarity scores. Nothing in it is synthesised.

## Verify without a database

```bash
cd backend
python scripts/verify_offline.py   # 47 checks, no Postgres/network needed
pytest tests -q                    # same logic as pytest cases
python scripts/dim_sweep.py        # reproduces the embedding-width choice
```

## Deliberate omissions

- **No Alembic.** One schema owner, no deployed data. `create_all` plus an explicit
  extension/index step is enough until a migration must preserve data.
- **Redis is optional infrastructure, not a dependency.** Caching is an interface: the
  in-memory backend is the default and Redis is used only when `REDIS_URL` is set.
  Compose does run a `redis` service and sets `REDIS_URL` for the API container, so the
  Docker path exercises the Redis backend; running the backend directly with
  `uvicorn` and no `REDIS_URL` uses the in-memory backend and behaves identically. The
  active backend is reported in the trace.
- **No provider registry.** Two implementations per interface; a dict lookup would add
  indirection without capability.
- **No ML intent classifier.** Five routing outcomes, keyword rules, and the matched
  keyword is shown in the trace so routing is never a black box.
