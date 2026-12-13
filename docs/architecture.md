# System Architecture — Self-Service Car Pickup & Return Inspection App

## 1. High-Level Architecture

```text
+-----------------------------------------------------------------------+
|                    React 19 + Vite Frontend (MFE)                     |
|   +-----------------------------+   +-----------------------------+   |
|   |        Customer MFE         |   |          Admin MFE          |   |
|   | Dashboard, Fleet, Booking,  |   | Fleet CRUD, Status Control, |   |
|   | 4-Side Pickup/Return, Recpt |   | Inspection & Deposit Review |   |
|   +--------------+--------------+   +--------------+--------------+   |
+------------------|---------------------------------|------------------+
                   |  REST / JSON + Bearer JWT       |
                   v                                 v
+-----------------------------------------------------------------------+
|             FastAPI API Gateway & Backend-for-Frontend (BFF)          |
|  - Auth & RBAC (Supabase JWT verification, profiles.role)             |
|  - BFF Aggregators (/api/v1/bff/customer-dashboard, /admin-dashboard) |
|  - Security Middleware (Rate Limit, Headers, X-Request-ID, /metrics)  |
+----+--------------------+---------------------+------------------+----+
     |                    |                     |                  |
     v                    v                     v                  v
+----------+      +---------------+     +--------------+   +---------------+
| Supabase |      | Upstash Redis |     |   MongoDB    |   |   RabbitMQ    |
| Postgres |      | (or In-Memory |     |  (Inspection |   | (or Local Log |
| + Auth   |      |  TTL Fallback)|     |  Documents)  |   |   Fallback)   |
| + Storage|      +---------------+     +--------------+   +---------------+
+----------+                                    ^                  ^
     |                                          |                  |
     +---- CDC Webhook (/integrations/cdc/supabase) ---------------+
     +---- Legacy ERP Adapter (/integrations/legacy/fleet-export)
```

---

## 2. Micro Frontends (MFE) & Backend-for-Frontend (BFF)

- **Customer MFE** (`frontend/src/mfe/customer/CustomerRoutes.jsx`): Discovery, reservations, 4-side pickup inspection, pickup confirmation, return comparison, fuel/odometer entry, and digital receipts.
- **Admin MFE** (`frontend/src/mfe/admin/AdminRoutes.jsx`): Fleet creation/status management and return inspection/deposit approval queue.
- **FastAPI BFF** (`backend/app/routers/bff.py`):
  - `GET /api/v1/bff/customer-dashboard`
  - `GET /api/v1/bff/admin-dashboard`
  Aggregates vehicles, bookings, receipts, and KPIs in a single round-trip tailored to each MFE.

---

## 3. Dual Database & Storage Strategy

- **Supabase PostgreSQL** (`profiles`, `vehicles`, `bookings`, `receipts`):
  - Enforces Row-Level Security (RLS) using the caller's verified JWT (`get_authenticated_supabase_client`).
  - Migration alignment provided in `backend/sql/001_initial_schema_alignment.sql`.
- **Supabase Storage (`inspection-photos` bucket):**
  - Stores binary vehicle photos (`front`, `rear`, `left`, `right`) under `{user_id}/{booking_id}/{stage}/...`.
  - PostgreSQL stores lightweight JSONB photo references (`bucket`, `path`, `signed_url`, `uploaded_at`), never image binaries.
- **MongoDB (`backend/app/services/mongo_service.py`):**
  - Stores flexible inspection documents (`inspection_reports`) when `MONGODB_URI` is configured; reports `persisted: false` honestly when unconfigured.

---

## 4. Caching, Event Streaming, CDC & Legacy Integration

- **Caching (`backend/app/services/cache_service.py`):** Upstash Redis REST (`UPSTASH_REDIS_REST_URL`, `UPSTASH_REDIS_REST_TOKEN`) caches public vehicle listings and details (`60s` TTL) with automatic invalidation on admin mutations, bookings, and inspections. Falls back to an in-memory TTL cache locally.
- **Event Streaming (`backend/app/services/event_service.py`):** Publishes domain events (`booking.created`, `booking.cancelled`, `inspection.pickup_submitted`, `inspection.return_submitted`, `receipt.generated`, `receipt.reviewed`) to RabbitMQ topic exchange `fleetpass.events` when `RABBITMQ_URL` is configured, or records locally in `local-event-log`.
- **CDC & Legacy Integration (`backend/app/routers/integrations.py`):**
  - `POST /api/v1/integrations/cdc/supabase`: Receives Supabase database change webhooks, invalidates caches, and emits CDC events.
  - `GET /api/v1/integrations/legacy/fleet-export`: Translates live fleet state into flat `LEGACY_ERP_FLEET_V1` records for legacy ERP consumers.

---

## 5. Security, Observability, Deployment & Scaling

- **Security:**
  - Every protected endpoint verifies the Bearer JWT via Supabase Auth (`client.auth.get_user(token)`).
  - `user_id` is strictly derived from the verified JWT — frontend-supplied `user_id` values are ignored.
  - Admin endpoints enforce `profiles.role == "admin"` (`403 Forbidden` otherwise).
  - Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store` on auth/bookings) and sliding-window auth rate limiting (`30 req/min`).
- **Observability:**
  - `X-Request-ID` correlation header and `X-Process-Time-Ms` latency header on all responses.
  - Endpoints: `/health`, `/health/supabase`, `/health/integrations`, and `/metrics`.
- **Deployment & Scaling (No Docker Required Locally):**
  - **Frontend:** Static Vite build (`frontend/dist`) deployable to Vercel, Cloudflare Pages, or Netlify CDN.
  - **Backend:** Stateless FastAPI (`uvicorn` / `gunicorn` workers) horizontally scalable behind a load balancer; shared state lives in Supabase Postgres/Storage, Upstash Redis, MongoDB Atlas, and RabbitMQ/CloudAMQP.
