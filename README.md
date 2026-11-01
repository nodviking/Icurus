# ICURUS

A research workspace for satellite data in which every number is computed, never generated.
Specified in `docs/` (ICU-VIS-001, ICU-IA-001, ICU-WF-001); D-8 is amended in `docs/decisions/`.

| Folder | What |
|---|---|
| `app/` | Desktop + web front end on Fanwit (Tauri 2, Svelte 5). ICURUS lives in `app/src/app/modules/icurus` |
| `backend/` | FastAPI API, engine (Tools T-01..T-35, checks CC-1..CC-8, grade, Evidence), LangGraph orchestrator, workers (Python 3.12) |
| `infra/` | `docker-compose.yml`: PostGIS, Redis, MinIO, TiTiler, Mailpit (optional in development) |

## Run it (development)

Needs Node 24 + pnpm, Python 3.12 + [uv](https://docs.astral.sh/uv/), Rust (desktop only) and PostgreSQL.
Docker is optional: without it the API keeps files on disk, runs jobs in-process and writes emails to
a development outbox (`GET /api/dev/outbox`, and the API log).

```sh
cp .env.example .env                       # add GROQ_API_KEY (the planner and answers need it)
createdb icurus                            # or: docker compose -f infra/docker-compose.yml up -d (see .env.example)
cd backend && uv sync --all-extras
uv run alembic upgrade head
uv run icurus-seed-demo                    # once: computes the Demo Project from real Sentinel data (several minutes)
uv run icurus-api                          # API on :8000
cd .. && pnpm install                      # from the root or app/; installs app/
pnpm dev                                   # web on :3000 (proxies /api to :8000)
pnpm tauri dev                             # desktop (talks to :8000 directly; sign-in through the system browser)
```

Every new account gets a copy of the Demo Project (Joshimath vegetation change and slope scars,
the 2022 Assam flood from Sentinel-1). Its values are real computations on stored inputs, marked
"Demo data".

## Check it

```sh
cd app && pnpm check && pnpm test         # types (no warnings allowed) and unit tests
cd app && pnpm test:e2e --project app      # Playwright on the production build; API tests skip if :8000 is down
cd app && pnpm fw doctor                   # Fanwit health (CSP, capabilities, presets)
cd app/src-tauri && cargo test
cd backend && uv run pytest && uv run ruff check src tests
```

Backend tests need a Postgres database `icurus_test` (override with `ICURUS_TEST_DATABASE_URL`).

## Deploy notes

- Set `ICURUS_ENV=prod`. The API then refuses to start unless `ICURUS_SECRET_KEY` is a random value of at
  least 32 characters, `ICURUS_COOKIE_SECURE=true` and `ICURUS_WEB_ORIGIN` is `https://`.
- Use `ICURUS_STORAGE=s3` and `ICURUS_QUEUE=redis` with one or more `arq icurus.worker.WorkerSettings` workers.
- Desktop builds read the API origin from the `icurus.api.url` setting; its origin must be in the Tauri CSP.
- Keys for external STAC catalogues are encrypted with the secret key, never shown again, and never sent
  to the browser or the language model.
