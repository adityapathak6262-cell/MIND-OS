# Deployment operations

MIND-OS is a prototype. Complete your organization's security, privacy, consent, and legal review before using real student data. This repository does not include browser login, a public hosting configuration, legal certification, a managed key store, or an automatic data-retention job.

## Container deployment

1. Install Docker Engine with the Compose plugin.
2. Copy `.env.example` to `.env` and replace every example password. Use long random URI-safe passwords for both the PostgreSQL bootstrap account and the separate application account. Keep `.env` outside version control.
3. Set `APP_MODE` to production through Compose (already configured there), `API_KEYS_JSON` to an operator-issued 32-character-or-longer API key and tenant/role mapping, and `CORS_ORIGINS` to the exact HTTPS origin of the trusted frontend. Do not place a production API key in React, a browser, or a public prompt.
4. Start the services with `docker compose up --build -d`. On a new database volume, the initialization script creates the application login/database; the backend waits for PostgreSQL, checks the database role, and applies pending migrations. The API connects as the application role, not the PostgreSQL bootstrap superuser. Existing volumes do not rerun initialization scripts; provision the role/database separately before configuring an existing database.
5. Run `python scripts/smoke.py https://your-host --api-key YOUR_SECRET` from a trusted operator environment. The smoke check verifies `/health`, `/ready`, security headers, and optionally the configured identity. It does not replace security testing or verify the browser UI's login.

Terminate HTTPS at a trusted reverse proxy/load balancer and restrict its routes, request size, and rate limits. Configure `FORWARDED_ALLOW_IPS` to only the trusted proxy IPs or CIDRs; never use `*` on an internet-facing deployment. This controls which proxy-provided client address Uvicorn trusts for IP-based rate limiting. Keep PostgreSQL private; restrict database network access and use a dedicated non-superuser account without `BYPASSRLS`. Compose exposes only the API port. Store keys and passwords in the hosting platform's secret manager rather than in an image or deployment repository.

The React UI is served by FastAPI from the built static bundle. Production API keys are for trusted service-to-service use only; browser sign-in requires a separate identity provider and a server-side backend-for-frontend.

## Migrations, backup, and restore

Migrations are applied transactionally, once, under a PostgreSQL advisory lock. Existing rows are retained by schema upgrades; review any legacy demo records before applying organizational retention rules. Demo seed data is applied once and only in demo mode. Do not manually edit migration history or use destructive schema-reset commands against a deployment.

Back up the database using the hosting provider's supported, encrypted backup service where possible. PostgreSQL row-level security is forced even for table owners, so a complete logical backup/restore must use a privileged database backup identity that can bypass RLS; do not use the application login or it may fail or omit tenant data. For a Compose deployment, the bootstrap superuser credential is available only inside the database container. A logical backup can be streamed to a protected operator machine:

```sh
docker compose exec -T db sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h 127.0.0.1 -U "$POSTGRES_USER" "$MINDOS_DB_NAME" --format=custom' \
  > mindos-backup.dump
```

Restrict access to the backup and encrypt it according to organizational policy; it may contain student identifiers, responses, educator notes, and audit data. Test restore procedures in an isolated database before relying on them. For a custom-format dump, restore into an empty, isolated database using the appropriate owner/role:

```sh
docker compose exec -T db sh -c \
  'PGPASSWORD="$POSTGRES_PASSWORD" pg_restore -h 127.0.0.1 -U "$POSTGRES_USER" -d "$MINDOS_DB_NAME" --clean --if-exists' \
  < mindos-backup.dump
```

The restore example is destructive to objects in the selected target database. Never point it at production unless performing an explicitly planned recovery with a verified backup and recovery procedure.

The application provides tenant-authorized student export and deletion endpoints. API deletion removes the student's live profile, sessions, attempts, and class submissions but does not remove audit events or copies in backups. There is no scheduled retention worker; operators must define and implement retention, backup expiry, and deletion-from-backup procedures for their deployment. `DELETE /api/privacy/student/{student_id}` is immediate and irreversible for live records.

## Skill/API package

See `skill/SKILL.md` and `skill/manifest.json` for capabilities, key setup, limits, data handling, and model limitations. These files describe a pricing-neutral HTTP integration; they do not claim approval by or compatibility with an unspecified marketplace.
