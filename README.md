# FleetPass – Self-Service Car Pickup & Return Inspection System

[![CI Checks & Security Scan](https://img.shields.io/badge/CI-Ruff%20%7C%20Pytest%20%7C%20Oxlint%20%7C%20Trivy-blue)](.github/workflows/ci.yml)

**FleetPass** is a full-stack self-service car rental pickup, return inspection, and condition-verification web platform designed by [@ananthika123](https://github.com/ananthika123) for hackathon evaluation and rapid airport/hub fleet operations.

It combines a modular **React 19 + Vite 8** frontend (Customer & Admin Micro Frontends with **Capacitor** config for mobile packaging) with a **Python 3.13 + FastAPI** backend (REST, BFF aggregation, and Strawberry GraphQL), backed by **Supabase (PostgreSQL + Auth + Storage)**, **MongoDB Atlas**, **Redis Cloud**, **RabbitMQ (CloudAMQP)**, and an **OpenCV** visual-difference comparison engine.

---

## Table of Contents

1. [Problem Statement](#1-problem-statement)
2. [Proposed Solution](#2-proposed-solution)
3. [Key Features](#3-key-features)
4. [Technology Stack](#4-technology-stack)
5. [System Architecture](#5-system-architecture)
6. [Project Folder Structure](#6-project-folder-structure)
7. [Installation Prerequisites](#7-installation-prerequisites)
8. [Step-by-Step Local Setup](#8-step-by-step-local-setup)
9. [Environment Variable Setup](#9-environment-variable-setup)
10. [Database Migration Instructions](#10-database-migration-instructions)
11. [How to Run the Application](#11-how-to-run-the-application)
12. [API & Health-Check Endpoints](#12-api--health-check-endpoints)
13. [Testing Instructions](#13-testing-instructions)
14. [Mobile Browser Access Instructions](#14-mobile-browser-access-instructions)
15. [Known Limitations & Future Improvements](#15-known-limitations--future-improvements)
16. [Security Notes](#16-security-notes)
17. [Contribution & License](#17-contribution--license)

---

## 1. Problem Statement

Traditional car rental pickup and return workflows rely heavily on manual rental-counter queues, physical document checks, paper condition sheets, and manual key handovers:

- Renters frequently spend 30–40 minutes waiting at airport or city counters before getting keys.
- Pre-existing scratches or dents are rarely documented systematically with time-stamped 4-side evidence, causing post-trip damage disputes.
- Customers lack transparent price breakdowns, real-time pickup/return status, and digital receipts before leaving the bay.

---

## 2. Proposed Solution

FleetPass streamlines the pickup-to-return lifecycle into a guided self-service workflow:

1. **Online Onboarding & Vehicle Discovery:** Customers register/sign in via Supabase Auth, submit driving licence details (masked PII, format/expiry checks, or Admin review), browse vehicles with calibrated **INR (`₹`)** rates, and view assigned parking bays.
2. **Pre-Unlock Booking Control:** Customers can create overlap-protected bookings and edit dates, times, or pickup/return hubs—or cancel—prior to vehicle unlock or pickup inspection start.
3. **Guided 4-Side Pickup & Return Photography:** Both pickup and return require validated `front`, `rear`, `left`, and `right` photos uploaded via `multipart/form-data` to Supabase Storage (`inspection-photos`), plus odometer and fuel/charge readings.
4. **Simulated Digital Car Unlock:** Eligible customers within their permitted pickup window (in `Asia/Kolkata` IST) trigger a backend-validated smart-lock unlock endpoint (`simulated_smart_lock`).
5. **OpenCV Visual Difference Inspection:** Return images are compared against pickup baseline images using OpenCV preprocessing, alignment, pixel/contour differencing, bounding-box highlights, and mismatch guards, with human Fleet Manager/Admin review before finalizing charges.
6. **Transparent Billing, Demo Payment & Digital Receipts:** Bookings compute `daily_rate × days`, 18% GST, and separate refundable security deposits on the backend, supporting **Pay at Pickup (`Pending`)** and **Demo UPI (`Demo Payment – No Real Money Transferred`)**, and generate downloadable `JSON`/`TXT` return receipts.

---

## 3. Key Features

### Customer Portal (`CustomerMfeApp`)
- **Customer Dashboard (`/dashboard`):** Live summary of active/upcoming reservations, fleet availability, active trips, and completed receipts.
- **Vehicle Browsing & Filtering (`/vehicles`, `/vehicles/:vehicleId`):** Search by model/hub/plate, filter by category, powertrain, and availability; transparent Indian Rupee (`₹`, `en-IN`) daily rates and separate security deposits.
- **Booking Management (`/bookings`, `/bookings/:bookingId`):**
  - Pre-unlock **Edit Booking** (recalculates duration, rental subtotal, 18% GST, deposit, and pending payment totals with PostgreSQL overlap checks) and **Cancel Booking**.
  - Automatic lockout of edit/cancel controls once pickup inspection begins or the vehicle is unlocked.
  - Itemized **INR Price Breakdown** and **Payment History & Settlement** section.
- **Simple Hackathon Payments (`/bookings/:bookingId/payment`):**
  - **Option A – Pay at Pickup:** Booking initialized with `Pending` payment status until settled at pickup desk.
  - **Option B – Demo UPI Payment:** Explicitly labeled **`Demo Payment – No Real Money Transferred`**; lets testers simulate `Successful` or `Failed` outcomes, stores transaction references, prevents duplicate successful payments (`409 Conflict`), and **never** auto-unlocks a vehicle solely from payment clicks.
- **Pickup Inspection & Confirmation (`/bookings/:bookingId/pickup-inspection`, `/pickup-confirmation`):** Independent 4-side file uploads (`PNG`, `JPG`, `JPEG`, `WEBP` up to 10 MB), restore-on-refresh via Supabase signed URLs, and baseline fuel/odometer confirmation.
- **Simulated Vehicle Unlock (`/bookings/:bookingId/unlock` & in-page panel):** Enforces customer ownership, valid reservation status, and `Asia/Kolkata` (IST) pickup time windows on the FastAPI backend before invoking the **Simulated Smart-Lock Adapter** (`adapter_mode: "simulated_smart_lock"` — not real physical car hardware) and logging unlock audit history in PostgreSQL (`vehicle_unlock_events`).
- **Return Inspection & AI Visual Comparison (`/return-inspection`, `/return-metrics`, `/ai-comparison`):** Captures 4-side return photos, runs mismatch detection per side (`/verify-side`) and full OpenCV visual-difference analysis (`/analyze`), rendering bounding boxes (`{x, y, w, h}`) over detected contour regions.
- **Booking History & Digital Receipts (`/bookings/:bookingId/receipt`):** Itemized settlement calculation (base rental, 18% GST, extra mileage, refueling adjustment, admin-authorized damage fees, service fee), payment status/method/reference, separate refundable deposit status, and `JSON`/`TXT` download.

### Admin & Fleet Operations Portal (`AdminMfeApp` at `/admin`)
- **Fleet Inventory & Category INR Pricing:** Add, edit, toggle status, delete (guarded against open bookings), configure category INR rates (`PATCH /api/v1/vehicles/pricing-config`), and upgrade legacy `< ₹500` database rates (`POST /api/v1/vehicles/sync-inr-pricing`).
- **Booking & Desk Settlement Controls:** Approve/cancel reservations, mark `Pay at Pickup` payments as `Successful` or `Refunded`, and monitor unlock audit logs.
- **AI Inspection Review & Deposit Release:** Inspect pickup vs. return photos side by side with OpenCV bounding boxes, record human verification decisions (`Approved` / `Flagged` / `Resolved`), authorize damage fees, and trigger simulated security deposit release (`Pending Release` -> `Released` / `Partially Retained`).
- **Driving Licence Queue & Live Integration Telemetry:** Review submitted driving licences (stored masked) and inspect live integration health, RabbitMQ events, MongoDB reports, and `/metrics`.

---

## 4. Technology Stack

| Layer | Technologies Used in This Repository |
| :--- | :--- |
| **Frontend** | React `19.3.1`, Vite `8.4.0`, React Router `7.18.7`, Lucide React `1.90.0`, custom responsive CSS ([`theme.css`](frontend/src/styles/theme.css)) *(Tailwind CSS is not installed; styling uses custom CSS variables and responsive grid utilities)*, Capacitor config ([`capacitor.config.json`](frontend/capacitor.config.json)) |
| **Frontend Linting** | `oxlint` (`1.94.0`) |
| **Backend API & BFF** | Python `3.13`, FastAPI, Pydantic, Uvicorn, Strawberry GraphQL (`/graphql`), SQLAlchemy ORM models (`backend/app/db/models.py`) |
| **Primary SQL, Auth & Object Storage** | **Supabase** — PostgreSQL (Row Level Security, `SECURITY DEFINER` RPCs, exclusion constraints), Supabase Auth (JWT verification), Supabase Storage bucket (`inspection-photos`) |
| **NoSQL Inspection Archive** | **MongoDB Atlas** via `pymongo` (`damage_comparisons`, `inspection_reports`, `inspection_audit_logs`; gracefully disabled/reported when unconfigured) |
| **Distributed Cache** | **Redis Cloud** via `redis-py` (`REDIS_URL`) or Upstash REST (`UPSTASH_REDIS_REST_URL` / `UPSTASH_REDIS_REST_TOKEN`), with in-memory TTL fallback |
| **Event Streaming & CDC** | **RabbitMQ (CloudAMQP)** via `aio-pika` + `pika` (durable topic exchanges, DLX/DLQ topology, acknowledgements, local fallback event log), Supabase CDC ingest endpoint (`/api/v1/integrations/cdc/supabase`), Legacy ERP export (`/api/v1/integrations/legacy/fleet-export`) |
| **Computer Vision** | **OpenCV** (`opencv-python-headless`) + NumPy + Pillow — CLAHE lighting normalization, ORB keypoint alignment, `absdiff`, Otsu/morphological thresholding, and bounding-box contour detection |
| **Testing, Security & CI** | `pytest`, `ruff`, `bandit`, `pip-audit`, `npm audit`, Trivy, GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)), Docker Compose + Prometheus config (`monitoring/prometheus.yml`) |

---

## 5. System Architecture

FleetPass uses a **Modular Micro Frontend (Customer + Admin lazy bundles)** communicating with a **FastAPI Backend + Backend-for-Frontend (BFF)** layer over REST (`/api/v1/*`, `/api/vehicles/*`) and GraphQL (`/graphql`). All secrets and authorization checks stay on the backend, and user JWTs are forwarded to Supabase so PostgreSQL Row Level Security (RLS) enforces customer vs. admin isolation.

```mermaid
flowchart LR
    subgraph Client["React 19 + Vite Frontend (MFE Shell)"]
        Cust["Customer MFE<br/>(/dashboard, /vehicles, /bookings,<br/>/payment, /pickup, /unlock, /return, /receipt)"]
        Adm["Admin MFE<br/>(/admin, Pricing Sync, Payments,<br/>AI Review, Licence & Audit)"]
        Demo["Offline Demo Sandbox<br/>(Optional localStorage mode)"]
    end

    subgraph API["FastAPI Backend + BFF (Port 8000)"]
        BFF["BFF & REST Routers<br/>/api/v1/* & /api/vehicles/*"]
        GQL["Strawberry GraphQL<br/>/graphql"]
        AI["OpenCV Visual Diff Engine<br/>(CLAHE + ORB + Contours)"]
        Lock["Simulated Smart-Lock Controller<br/>(IST Window + Audit Log)"]
    end

    subgraph Cloud["External Services (via Root .env)"]
        SupaDB["Supabase PostgreSQL + Auth<br/>(RLS, RPCs, Overlap Constraint)"]
        SupaStore["Supabase Storage<br/>(Bucket: inspection-photos)"]
        Redis["Redis Cloud / Upstash<br/>(Vehicle List Cache + Fallback)"]
        Mongo["MongoDB Atlas<br/>(AI Reports & Audit Docs)"]
        Rabbit["RabbitMQ CloudAMQP<br/>(Topic Exchange + DLX/DLQ)"]
    end

    Cust -->|JWT Bearer + FormData| BFF
    Adm -->|JWT Bearer| BFF
    Cust --> GQL

    BFF --> AI
    BFF --> Lock
    BFF -->|Forwarded User JWT| SupaDB
    BFF -->|Signed URLs / Uploads| SupaStore
    BFF <-->|Read / Invalidate| Redis
    AI -->|Save Comparison Docs| Mongo
    BFF -->|Async Domain Events| Rabbit
```

---

## 6. Project Folder Structure

```text
SelfServiceCarRental/
├── .env.example                           # Environment template (copy to .env; never commit .env)
├── .gitignore
├── docker-compose.yml                     # Optional container setup (backend, frontend, prometheus)
├── README.md                              # Project documentation
├── DEMO.md                                # Step-by-step hackathon demo script
├── .github/workflows/ci.yml               # Secret scan, Ruff, Bandit, pip-audit, Pytest, Oxlint, Vite build, Trivy
├── monitoring/prometheus.yml              # Optional Prometheus scrape configuration
├── docs/
│   ├── architecture.md
│   ├── deployment.md
│   ├── FleetPass_Hackathon_Presentation.pptx
│   ├── generate_presentation.py
│   └── architecture/*.mmd                 # Mermaid architecture diagrams
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml                     # Ruff & Pytest config
│   ├── requirements.txt
│   ├── sql/                               # Manual idempotent PostgreSQL migrations (001 → 007)
│   │   ├── 001_initial_schema_alignment.sql
│   │   ├── 002_seed_vehicles.sql
│   │   ├── 003_hackathon_extensions.sql
│   │   ├── 004_vehicle_unlock_events.sql
│   │   ├── 005_inr_pricing_and_booking_audit.sql
│   │   ├── 006_seed_indian_fleet_vehicles.sql
│   │   └── 007_inr_vehicle_pricing_and_payments.sql
│   ├── app/
│   │   ├── main.py                        # FastAPI app factory, CORS, middleware, routers
│   │   ├── core/                          # config.py, logging.py, observability.py, pricing.py, security.py, timezone.py
│   │   ├── db/                            # supabase.py, models.py (SQLAlchemy)
│   │   ├── graphql/                       # Strawberry GraphQL schema (/graphql)
│   │   ├── routers/                       # auth, vehicles, bookings, payments, inspections, digital_key, ai_inspection, receipts, bff, licence, parking, notifications, integrations, system
│   │   ├── schemas/                       # Pydantic request/response contracts
│   │   └── services/                      # Business logic, OpenCV diff, Redis cache, Mongo archive, RabbitMQ bus, Supabase Storage
│   └── tests/                             # Pytest suite (15 test modules, 60 test cases)
└── frontend/
    ├── Dockerfile
    ├── capacitor.config.json              # Capacitor mobile bundle settings
    ├── index.html
    ├── package.json
    ├── vite.config.js                     # Vite config (reads .env from project root via envDir)
    ├── public/vehicles/                   # Local vehicle studio photography
    └── src/
        ├── App.jsx                        # Lazy-loaded Customer & Admin MFE routing
        ├── components/                    # AppLayout, BookingManageModals, FourSidePhotoUploader, FuelOdometerForm, MobileUnlockPanel, AdminOperationsPanels, VehicleCard, StatusBadge, StatCard
        ├── context/                       # RentalContext.jsx & useRental.js
        ├── data/mockData.js               # Demo sandbox dataset
        ├── mfe/                           # customer/CustomerMfeApp.jsx, admin/AdminMfeApp.jsx, mfeEventBus.js
        ├── pages/                         # Customer & Admin screens (including BookingPaymentPage.jsx)
        ├── services/api.js                # FastAPI REST & BFF client
        ├── styles/theme.css               # Responsive design system CSS
        └── utils/                         # currency.js (INR ₹ / GST), datetime.js (Asia/Kolkata IST)
```

---

## 7. Installation Prerequisites

- **Python:** `3.13` (recommended; repository uses `backend/.venv` on Windows)
- **Node.js & npm:** Node.js `22+` (`npm.cmd` recommended on Windows PowerShell if `npm.ps1` execution is restricted)
- **Supabase Project:** Required for Live mode (Authentication, PostgreSQL tables, and Storage bucket `inspection-photos`)
- **Optional Cloud Services:** MongoDB Atlas (`MONGODB_URI`), Redis Cloud (`REDIS_URL`) or Upstash Redis, RabbitMQ / CloudAMQP (`RABBITMQ_URL`) — the backend includes safe fallback modes when these optional services are unset or offline.

---

## 8. Step-by-Step Local Setup

### Backend Setup (`backend/`)

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Frontend Setup (`frontend/`)

```powershell
cd frontend
npm.cmd install
```

*(Note: On Windows PowerShell, use `npm.cmd` if PowerShell execution policy blocks `npm.ps1`.)*

---

## 9. Environment Variable Setup

Copy the sample file to `.env` in the **project root** (Vite reads from the project root automatically):

```powershell
Copy-Item .env.example .env
```

Key variables defined in [`.env.example`](.env.example):

| Variable | Purpose | Required |
| :--- | :--- | :--- |
| `APP_NAME`, `APP_ENV`, `LOG_LEVEL` | Application display name, runtime mode, log level | Defaulted |
| `BACKEND_HOST`, `BACKEND_PORT` | Uvicorn bind host/port (`127.0.0.1:8000`, or `0.0.0.0` for LAN) | Defaulted |
| `CORS_ORIGINS` | Comma-separated allowed frontend origins (include localhost and phone LAN IP) | Required for cross-origin access |
| `VITE_API_BASE_URL` | FastAPI base URL for Vite frontend (e.g., `http://127.0.0.1:8000` or LAN IP `http://192.168.x.x:8000`) | Recommended |
| `SUPABASE_URL`, `SUPABASE_KEY` | Supabase project URL and publishable/anon key (never put `service_role` in frontend) | Required for Live mode |
| `SUPABASE_STORAGE_BUCKET` | Inspection photo bucket name (`inspection-photos`) | Default: `inspection-photos` |
| `REDIS_URL` *(or `UPSTASH_REDIS_REST_URL` / `TOKEN`)* | Redis Cloud / Upstash connection string for fleet caching | Optional (falls back to memory) |
| `MONGODB_URI`, `MONGODB_DB` | MongoDB Atlas connection string & DB name for AI reports/audit logs | Optional |
| `RABBITMQ_URL` | RabbitMQ / CloudAMQP `amqps://` URI for async events | Optional (falls back to local log) |

> **Never commit `.env` or paste real keys, passwords, or JWTs into code or documentation.**

---

## 10. Database Migration Instructions

All PostgreSQL migrations are located in `backend/sql/` and are **not executed automatically**. Open your **Supabase Dashboard → SQL Editor** and execute them **manually in exact numerical order**:

1. **[`001_initial_schema_alignment.sql`](backend/sql/001_initial_schema_alignment.sql)** — Non-destructively aligns `profiles`, `vehicles`, `bookings`, `receipts`, booking overlap constraints (`bookings_no_overlap`), hardened RLS policies, `SECURITY DEFINER` RPCs, and `inspection-photos` storage bucket policies.
2. **[`002_seed_vehicles.sql`](backend/sql/002_seed_vehicles.sql)** — Idempotently seeds baseline vehicles with calibrated INR daily rates.
3. **[`003_hackathon_extensions.sql`](backend/sql/003_hackathon_extensions.sql)** — Adds additive tables/policies for `driving_licences`, `parking_bays`, `digital_key_sessions`, `maintenance_records`, `notifications`, and `fleet_manager` role support.
4. **[`004_vehicle_unlock_events.sql`](backend/sql/004_vehicle_unlock_events.sql)** — Creates `vehicle_unlock_events` and RLS policies for persistent vehicle lock-status & unlock-attempt auditing.
5. **[`005_inr_pricing_and_booking_audit.sql`](backend/sql/005_inr_pricing_and_booking_audit.sql)** — Adds INR quote audit columns (`subtotal_amount`, `tax_amount`, `deposit_amount`) and pre-unlock booking edit/cancel tracking + RPCs.
6. **[`006_seed_indian_fleet_vehicles.sql`](backend/sql/006_seed_indian_fleet_vehicles.sql)** — Seeds 12 Indian-market vehicles across Bengaluru, Mumbai, Pune, Delhi NCR, Hyderabad, and Chennai hubs (`ON CONFLICT` safe).
7. **[`007_inr_vehicle_pricing_and_payments.sql`](backend/sql/007_inr_vehicle_pricing_and_payments.sql)** — Upgrades legacy `< ₹500` vehicle rates to realistic INR rates without changing vehicle availability or existing bookings, adds payment tracking columns to `bookings` & `receipts`, and creates `public.payments` with unique per-booking constraints and RLS policies.

*(Also confirm in **Supabase Storage** that the private bucket **`inspection-photos`** exists or is created by `001`.)*

---

## 11. How to Run the Application

Open two terminals from the repository root:

**Terminal 1 — FastAPI Backend (`http://127.0.0.1:8000`):**
```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Terminal 2 — React + Vite Frontend (`http://localhost:5173`):**
```powershell
cd frontend
npm.cmd run dev -- --port 5173
```

Interactive OpenAPI docs are available at **`http://127.0.0.1:8000/docs`**, and GraphQL playground at **`http://127.0.0.1:8000/graphql`**.

**Optional Docker Compose (`docker-compose.yml`):**
```powershell
docker compose up --build
# With Prometheus monitoring profile:
docker compose --profile monitoring up --build
```

---

## 12. API & Health-Check Endpoints

| Domain | Endpoints | Auth Role |
| :--- | :--- | :--- |
| **System & Observability** | `GET /`, `GET /health`, `GET /health/supabase`, `GET /health/integrations`, `GET /metrics`, `POST /graphql` | Public *(non-sensitive telemetry only)* |
| **Authentication (`/api/v1/auth`)** | `POST /register`, `POST /login`, `POST /logout`, `GET /me`, `PATCH /me`, `GET /admin-check` | Public / Bearer JWT / Admin |
| **Vehicles & INR Pricing (`/api/v1/vehicles`)** | `GET /`, `GET /available`, `GET /{vehicle_id}`, `GET /pricing-config`, `PATCH /pricing-config`, `POST /sync-inr-pricing`, `POST /`, `PATCH /{vehicle_id}`, `DELETE /{vehicle_id}`, `POST /{vehicle_id}/readiness` | Public read; Admin/Fleet write |
| **Bookings (`/api/v1/bookings`)** | `POST /`, `GET /`, `GET /{booking_id}`, `PATCH /{booking_id}`, `PATCH /{booking_id}/status`, `POST /{booking_id}/cancel` | Customer (own) / Admin (all) |
| **Payments (`/api/v1`)** | `POST /payments`, `GET /payments`, `GET /bookings/{booking_id}/payment`, `PATCH /payments/{payment_id}/status` | Customer (own) / Admin (`PATCH`) |
| **Inspections & Photos (`/api/v1/bookings/{id}/...`)** | `GET /inspections/photos`, `POST /inspections/photos`, `DELETE /inspections/photos/{side}`, `POST /pickup-inspection`, `POST /return-inspection` | Customer (own) / Admin |
| **Mobile Car Unlock & Digital Key** | `POST /api/vehicles/{vehicle_id}/unlock`, `GET /api/vehicles/{vehicle_id}/lock-status`, `POST /api/v1/digital-keys/{booking_id}/request`, `POST /api/v1/digital-keys/{booking_id}/unlock`, `GET /api/v1/digital-keys/{booking_id}/status`, `POST /api/v1/digital-keys/{booking_id}/override`, `GET /api/v1/digital-keys/audit/logs` | Customer (own) / Fleet Admin (`override`, `audit/logs`) |
| **AI Visual Inspection (`/api/v1/ai-inspections`)** | `POST /{booking_id}/verify-side`, `POST /{booking_id}/analyze`, `GET /{booking_id}`, `POST /{booking_id}/decision`, `POST /compare-uploads`, `GET /audit/logs` | Customer (own) / Fleet Admin (`decision`, `audit/logs`) |
| **Receipts & Deposits (`/api/v1`)** | `GET /receipts`, `POST /bookings/{booking_id}/receipt`, `GET /bookings/{booking_id}/receipt`, `GET /bookings/{booking_id}/receipt/download`, `POST /receipts/{receipt_id}/initiate-deposit-release`, `PATCH /receipts/{receipt_id}/review` | Customer (own) / Fleet Admin (`review`) |
| **Driving Licence, Bays & Notifications** | `GET /api/v1/licence/me`, `POST /submit`, `POST /upload-image`, `GET /all`, `PATCH /{user_id}/review`; `GET/POST /api/v1/parking/bays`; `GET /api/v1/notifications`, `POST /notifications/{id}/read` | Customer / Fleet Admin |
| **BFF & Integrations (`/api/v1`)** | `GET /bff/customer-dashboard`, `GET /bff/admin-dashboard`, `GET /integrations/events`, `POST /integrations/cdc/supabase`, `GET /integrations/legacy/fleet-export` | Customer / Fleet Admin |

---

## 13. Testing Instructions

Run backend linting and tests from `backend/`:

```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m pytest -v tests/
```

Run frontend linting and production bundle verification from `frontend/`:

```powershell
cd frontend
npm.cmd run lint
npm.cmd run build
```

All `15` backend test files (`60` test cases covering auth, RLS JWT forwarding, booking edit/cancel, INR pricing, Pay at Pickup / Demo UPI, 4-side inspection upload, OpenCV mismatch/damage tests, mobile car unlock rules, receipts, GraphQL, Redis, MongoDB, RabbitMQ, and security headers) run cleanly against mocked doubles without mutating live production rows.

---

## 14. Mobile Browser Access Instructions

To open FleetPass on a smartphone on the same Wi-Fi network:

1. Find your PC's local IPv4 address (for example `192.168.1.5`) via `ipconfig`.
2. In root `.env`:
   - Set `VITE_API_BASE_URL=http://192.168.1.5:8000` (note [`api.js`](frontend/src/services/api.js) also auto-resolves `window.location.hostname:8000` if `VITE_API_BASE_URL` is omitted).
   - Ensure `CORS_ORIGINS` includes `http://192.168.1.5:5173`.
3. Start FastAPI bound to all interfaces (`0.0.0.0`) and Vite with `--host`:

```powershell
# Terminal 1 (Backend)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Terminal 2 (Frontend)
cd frontend
npm.cmd run dev -- --host --port 5173
```

4. Allow inbound TCP ports `8000` and `5173` in Windows Defender Firewall on your Private network if prompted, then visit `http://192.168.1.5:5173` on your mobile browser.

---

## 15. Known Limitations & Future Improvements

- **Simulated Smart-Lock Adapter:** Vehicle unlock (`simulated_smart_lock`) validates customer ownership, active booking status, and `Asia/Kolkata` pickup window on the backend and logs events in Supabase, but does **not** control physical vehicle doors without OEM telematics / BLE hardware integration.
- **OpenCV Heuristic Visual Comparison (Not a Trained ML Damage Classifier):** `OpenCvVisualDiffProvider` performs CLAHE + ORB alignment + pixel difference & contour bounding-box extraction. Dramatic viewpoint changes, lighting shifts, or different vehicles are flagged as elevated/mismatch (`Visual Difference Assessment`) and routed to mandatory Admin human review rather than auto-charging customers. Future work can swap in a fine-tuned vision model behind `VisionComparisonProvider`.
- **Simulated Payments Only:** `Pay at Pickup` and `Demo UPI` (`Demo Payment – No Real Money Transferred`) do not integrate a live Razorpay/Stripe/NPCI UPI gateway or transfer real funds.
- **Simulated / Manual Driving Licence Verification:** Formats and expiry are checked and PII is masked (`****`), with Admin approval workflow; there is no live integration with government RTO / Parivahan APIs.
- **Runtime Category Pricing Overrides:** Admin updates via `PATCH /api/v1/vehicles/pricing-config` persist immediately to matching vehicles in Supabase, while default category tariff rules remain in-memory across server restarts until backed by a dedicated config table.
- **Offline Demo Sandbox Mode:** Intended strictly for UI evaluation when live Supabase credentials or network connectivity are unavailable; state is persisted only in browser `localStorage`.

---

## 16. Security Notes

- **Never commit `.env`**, API keys, database passwords, Redis/MongoDB/RabbitMQ URIs, or Supabase `service_role` keys.
- All frontend requests send the signed-in user's Supabase JWT (`Authorization: Bearer <token>`), and FastAPI forwards that JWT cleanly to PostgREST and Storage so PostgreSQL **Row Level Security (RLS)** blocks cross-customer access (`user_id = auth.uid()`).
- Pricing, 18% GST, payable totals, security deposits, unlock eligibility windows, and admin role checks (`profiles.role`) are enforced strictly on the FastAPI backend—never trusted from frontend payloads or client-editable `user_metadata`.
- Security middleware attaches correlation IDs (`X-Request-ID`), strict headers (`X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`), and rate limits on `/api/v1/auth/login` and `/api/v1/auth/register`.

---

## 17. Contribution & License

- **Maintainer:** [@ananthika123](https://github.com/ananthika123)
- **Contributions:** Fork the repository, create a feature branch, run `ruff`, `pytest`, `oxlint`, and `vite build` locally before opening a pull request, and never include secrets or `.env` files in commits.
- **License:** **Not yet specified** (no `LICENSE` file is currently included in this repository).
