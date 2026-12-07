from __future__ import annotations

import os


# Unit tests always use disposable SQLite. Opt-in PostgreSQL tests have their
# own URL and override the session dependency with a dedicated QA database.
os.environ.update({
    "SUPPORTIQ_DATABASE_URL": "sqlite+pysqlite:///:memory:",
    "SUPPORTIQ_AUTH_ENABLED": "false",
    "SUPPORTIQ_ENV": "test",
    "SUPPORTIQ_AUTO_CREATE_SCHEMA": "true",
    "SUPPORTIQ_SEED_DEMO_DATA": "true",
    "SUPPORTIQ_DEMO_PASSWORD": "ChangeMe_LocalOnly",
    "SUPPORTIQ_MODEL_ARTIFACT_PATH": "tests/does-not-exist.joblib",
    "SUPPORTIQ_SEMANTIC_SEARCH": "false",
    "SUPPORTIQ_RAG_PROVIDER": "none",
})
