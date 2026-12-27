# Voice2Action — Operations & Runbook

## Log Inspection

```bash
docker compose logs -f backend
docker compose logs -f proxy
```

All backend logs are structured JSON with `correlation_id` and automatic redaction of sensitive keys (`api_key`, `token`, `secret`, `password`, `authorization`).

## Restarting Services Safely

```bash
docker compose restart backend
```

On startup, `run_startup_reconciliation` (`app/scheduler/reconciliation.py`) automatically marks any unfinished runs from before the restart as `interrupted` (or `indeterminate` if an `external_write` step was in flight), records missed scheduled occurrences as `missed` without replaying them, and restores active schedules.

## PostgreSQL Backup & Restore

### Backup

```bash
docker compose exec -T postgres pg_dump -U voice2action voice2action > backup_$(date +%Y%m%d_%H%M%S).sql
```

### Restore

```bash
cat backup_file.sql | docker compose exec -T postgres psql -U voice2action -d voice2action
```

> **Warning**: Never run `docker compose down -v` in production; `-v` permanently deletes the `postgres_data` volume.

## Troubleshooting

- **401 Unauthorized**: `DEMO_ACCESS_TOKEN` is set on the backend; include `Authorization: Bearer <token>` or `X-Demo-Token: <token>`.
- **429 Too Many Requests**: `AI_RATE_LIMIT_PER_MINUTE` was exceeded for billable AI routes.
- **503 Readiness Failure**: Check PostgreSQL container health (`docker compose ps`) and `DATABASE_URL`.
