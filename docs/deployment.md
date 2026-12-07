# Deployment design

The hosted educational application uses a single Azure VM with Docker Compose, HTTPS via Caddy, a React/nginx frontend, FastAPI, and an internal PostgreSQL database with pgvector. The public source repository is not the production control plane.

This export provides a local-only Compose configuration, generic production Dockerfiles and hardened model-free build recipes. It does not provide the live Azure environment, operator identity, deployment configuration, backups, release workflows or credentials. Do not connect this repository to an existing production environment.

For a separate deployment, review the [architecture](architecture.md) and [security policy](../SECURITY.md). Design a private database network, trusted TLS, a restricted runtime database identity, separate migration identity, strong secrets supplied by the environment, encrypted off-host backups and restore rehearsals. Disable demo seeding and local-only credentials. Require an approved exact-commit test result and documented rollback before any rollout. The local Compose file is not a production template.

The existing educational host is maintained from the private engineering repository; no live operations are performed by this portfolio's read-only CI.
