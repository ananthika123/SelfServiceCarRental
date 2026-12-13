# Deployment & Integration Operations Guide

## 1. Current Implementation vs. Optional External Services

| Component | Current Status | Notes |
|---|---|---|
| **Frontend (React + Vite)** | Working | Code-split Customer & Admin MFE chunks (`CustomerMfeApp`, `AdminMfeApp`) built into `frontend/dist`. |
| **Backend (FastAPI REST + BFF + GraphQL)** | Working | REST `/api/v1/*`, BFF `/api/v1/bff/*`, GraphQL `/graphql`, `/health`, `/metrics`. |
| **Supabase Auth, PostgreSQL & Storage** | Configured | Live `SUPABASE_URL` & `SUPABASE_KEY` connected (`/health/supabase` 200). Run SQL migrations `001` and `002` in Supabase SQL Editor. |
| **Upstash Redis** | Optional / Unconfigured | Set `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` in `.env` to enable distributed Redis caching; otherwise uses in-memory TTL fallback (not Redis). |
| **MongoDB Atlas** | Optional / Unconfigured | Set `MONGODB_URI` and `MONGODB_DB` in `.env` for flexible inspection document storage. |
| **RabbitMQ** | Optional / Unconfigured | Set `RABBITMQ_URL` in `.env` for durable topic exchange + DLX/DLQ messaging; otherwise uses bounded local event log. |
| **CDC (Change Data Capture)** | Webhook Receiver Ready | FastAPI `POST /api/v1/integrations/cdc/supabase` is implemented; configure a Supabase Database Webhook in Supabase Dashboard to invoke it. |

---

## 2. Production Deployment Steps (No Docker Required)

### Frontend (Static CDN — Vercel / Netlify / Cloudflare Pages)
1. Set build command: `npm run build` (working directory: `frontend`).
2. Set output directory: `frontend/dist`.
3. Configure environment variable: `VITE_API_BASE_URL=https://your-fastapi-domain.com`.

### Backend (FastAPI on Render / Railway / Fly / Windows or Linux VM)
1. Install Python 3.13+ dependencies:
   ```powershell
   cd backend
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. Set production `.env` variables:
   - `APP_ENV=production`
   - `CORS_ORIGINS=https://your-frontend-domain.com`
   - `SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_STORAGE_BUCKET=inspection-photos`
   - Optional: `UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`, `MONGODB_URI`, `MONGODB_DB`, `RABBITMQ_URL`
3. Start multiple workers (Linux: `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4`; Windows: `uvicorn app.main:app --host 0.0.0.0 --port 8000`).
4. Ensure `backend/sql/001_initial_schema_alignment.sql` has been applied so the `bookings_no_overlap` database exclusion constraint enforces double-booking prevention across all workers and instances.
