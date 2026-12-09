# Savesmi — Agent-Run Nigerian Market Intelligence & Comparison Platform

Phase 0 foundation for the re-imagined `savesmi.com`:
- **Backend (`backend/`)**: FastAPI + Postgres (Neon-ready) + typed message envelope + Guardian (kill switch, daily spend ceiling, caps) + proposal state machine + 13-agent registry + Phase 0 round-trip pipeline (Scout → Catalog Builder → Approval Agent → Mission Control → Product Manager) + Telegram webhook.
- **Mission Control (`web/`)**: Next.js App Router operations UI (Today, Approval Inbox, Agent Floor, Live Catalogue, Audit Log, Kill Switch).
- **Infrastructure (`infra/`)**: Terraform for Cloud Run (scale-to-zero, `max_instance_count = 2`), Pub/Sub + DLQ, Secret Manager, and Cloud Storage.

## Quick start (local)

```bash
# 1. Start local Postgres (pgvector)
docker compose up -d

# 2. Run backend tests
backend/.venv/bin/pytest -v backend/tests/test_phase0.py

# 3. Run the API locally (dev auth bypass is only permitted when SAVESMI_ENV=local)
SAVESMI_ENV=local DEV_AUTH_BYPASS=true backend/.venv/bin/savesmi serve

# 4. Run Mission Control (in another terminal)
cd web && npm run dev
```

Open `http://localhost:3000` and click **Run Demo Agent Round-Trip**, then approve the proposal in the **Approval Inbox** to watch the Product Manager publish it to the **Live Catalogue**.

## Connecting Neon (free plan)

Set `DATABASE_URL` to your Neon pooled Postgres connection string (EU region, e.g. `eu-central-1` or `eu-west-2`), then run:

```bash
DATABASE_URL="postgresql://..." backend/.venv/bin/savesmi migrate
DATABASE_URL="postgresql://..." backend/.venv/bin/savesmi seed
```

## Deploying to Google Cloud Run

1. Enable Blaze billing on your Savesmi Firebase/GCP project and claim your Google AI Pro $10/month Cloud credit in AI Studio.
2. In Cloud Console → Billing → Budgets & alerts:
   - Create **Spend Cap** budgets for Gemini API ($15) and Cloud Run ($10).
   - Create an **Alerts-only** budget for the whole project ($35).
3. Populate secrets (`savesmi-neon-database-url`, `savesmi-gemini-api-key`, `savesmi-telegram-bot-token`) in Secret Manager and apply `infra/`.
