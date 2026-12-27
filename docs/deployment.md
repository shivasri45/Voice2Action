# Voice2Action — Deployment Guide

## 1. Local Development (SQLite)

```powershell
# Backend
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -e ".[dev]"
Copy-Item .env.example .env
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000

# Frontend
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

## 2. Docker Compose Deployment (PostgreSQL + Caddy)

### Architecture

```text
Internet -> Caddy (:80 / :443) -> frontend (nginx) & backend (uvicorn --workers 1) -> postgres:16-alpine
```

### Configuration

Create a root `.env` (never commit it) with:

```env
POSTGRES_DB=voice2action
POSTGRES_USER=voice2action
POSTGRES_PASSWORD=<strong-password>
CORS_ORIGINS=["https://your-domain.example"]
DEMO_ACCESS_TOKEN=<strong-random-token>
AI_RATE_LIMIT_PER_MINUTE=30
SARVAM_API_KEY=<your-sarvam-key>
GITHUB_TOKEN=<fine-grained-read-only-pat>
TELEGRAM_BOT_TOKEN=<your-bot-token>
TELEGRAM_ALLOWED_CHAT_ID=<your-numeric-chat-id>
SCHEDULER_ENABLED=true
ENABLE_LOCAL_TOOL_TESTING=false
```

### Commands

```bash
docker compose config
docker compose build
docker compose up -d
docker compose ps
```

- **Database Migrations**: `backend/Dockerfile` runs `alembic upgrade head` automatically before starting `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1`.
- **Single-Worker Constraint**: Keep `--workers 1` because `APScheduler` and `LocalExecutionManager` run in-process.
- **HTTPS & Microphone Access**: Browsers require HTTPS (`https://...` or `localhost`) for `navigator.mediaDevices.getUserMedia`. For public deployment, replace `:80` in [`Caddyfile`](../Caddyfile) with your domain name so Caddy provisions automatic TLS certificates.

## 3. Cloud VM (e.g., AWS EC2) Checklist

- Inbound security group ports: `80/TCP` (HTTP redirect), `443/TCP` (HTTPS), `22/TCP` (SSH restricted to your IP). Do **not** expose `5432` or `8000` publicly.
- Set `DEMO_ACCESS_TOKEN` so unauthenticated callers cannot invoke billable AI endpoints or execute workflows.
