# Run SupportIQ locally

## Prerequisites

Git, Docker Desktop or Docker Engine with Compose v2. Use a regular local directory rather than a OneDrive/cloud-placeholder workspace. The default Compose profile binds the UI and API to loopback and uses a named PostgreSQL volume. It is not a production deployment.

From an authenticated checkout of this repository, run on Windows PowerShell:

```powershell
Copy-Item .env.example .env
docker compose config --quiet
docker compose up --build --detach --wait
docker compose ps
```

On Linux/macOS replace the first command with `cp .env.example .env`. Open http://localhost:5173. Use the demo password from your local .env with customer@supportiq-demo.com, agent@supportiq-demo.com, manager@supportiq-demo.com or admin@supportiq-demo.com. These accounts are fictional. Verify passwords from the local environment; existing database volumes keep their stored accounts. Do not reuse demo passwords for shared or hosted instances.

Run `docker compose logs --tail 100` for startup diagnostics and `docker compose stop` to stop without removing data. Do not delete named volumes unless you intend to erase the local demo database.

## Optional semantic retrieval

The default model-free profile uses lexical search and rule-based triage. For the vector profile set SUPPORTIQ_INSTALL_RAG=1 and SUPPORTIQ_SEMANTIC_SEARCH=true in the local .env; leave SUPPORTIQ_RAG_PROVIDER=none. Rebuild with Compose, then run:

```powershell
docker compose exec backend python -m app.services.semantic_search
```

The encoder is fetched from its pinned upstream when needed. No private trained artifact is included; review [dataset terms](dataset-attribution.md) before separately acquiring or training data.

## Developer checks

Install Python 3.12 and Node 22. From the repository root in PowerShell:

```powershell
python -m venv .venv
. .\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
Push-Location backend
python -m pytest -q
Pop-Location
npm.cmd --prefix frontend ci
npm.cmd --prefix frontend run build
npm.cmd --prefix frontend test
```

SQLite-backed unit tests use disposable data. The PostgreSQL, real encoder, migration and browser checks require their own isolated database and dependencies; see the [CI workflow](../.github/workflows/ci.yml) for the exact runner setup. Never point integration tests at a live database.
