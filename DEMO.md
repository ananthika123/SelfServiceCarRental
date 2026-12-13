# FleetPass – Hackathon & Evaluation Demo Guide

This walkthrough demonstrates the complete **FleetPass – Self-Service Car Pickup & Return Inspection System** end to end for hackathon judges, evaluators, and reviewers.

> **Important Transparency Note:** FleetPass demonstrates self-service rental workflows with a **Simulated Smart-Lock Controller** (no physical vehicle hardware actuation), an **OpenCV Visual-Difference Assistant** requiring human Admin sign-off (not a trained autonomous ML damage grader), **Simulated Hackathon Payments** (`Demo Payment – No Real Money Transferred`), and **Format + Manual Driving Licence Verification** (no live government RTO API).

---

## 1. Project Demo Introduction

During this demo, you will observe:
- **Customer Portal (`/dashboard`, `/vehicles`, `/bookings`):** Real INR (`₹`, `en-IN`) fleet pricing, overlap-protected booking creation, pre-unlock booking edit/cancellation, 4-side photo uploads (`front`, `rear`, `left`, `right`), simulated digital car unlock within `Asia/Kolkata` (IST) pickup windows, Pay at Pickup & Demo UPI workflows, return inspection + OpenCV damage diff highlights, and digital `JSON`/`TXT` return receipts.
- **Admin Operations Portal (`/admin`):** Fleet management, INR category tariff configuration + legacy rate sync, reservation controls, Desk Payment settlement (`Mark Paid` / `Mark Refunded`), OpenCV bounding-box damage review, deposit release workflow, and live integration telemetry.

---

## 2. Demo Prerequisites

### Live Mode Prerequisites (Full Cloud Stack)
1. Valid `.env` in project root (copied from [`.env.example`](.env.example)) configured with `SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_STORAGE_BUCKET=inspection-photos`, `CORS_ORIGINS`, and optional `MONGODB_URI`, `REDIS_URL`, `RABBITMQ_URL`.
2. All 7 SQL scripts in `backend/sql/` executed in order (`001` → `007`) in Supabase SQL Editor.
3. Supabase Storage bucket `inspection-photos` present.
4. At least **4 sample car photographs** (`front.jpg`, `rear.jpg`, `left.jpg`, `right.jpg`, under 10 MB each in PNG/JPG/JPEG/WEBP) ready on your machine—plus 1 extra mismatched car or scratched image to demonstrate OpenCV mismatch/damage detection.

### Quick Fallback Prerequisites (Offline Demo Sandbox)
- Only Node.js + Vite frontend is needed (`npm.cmd run dev`); no Supabase login or cloud database required. On `/login`, click **`Sandbox Customer`** or **`Sandbox Admin`**.

---

## 3. Startup Instructions

Run both services from the project root:

```powershell
# Terminal 1: FastAPI Backend (LAN-accessible for phone testing too)
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Terminal 2: React + Vite Frontend
cd frontend
npm.cmd run dev -- --host --port 5173
```

Open **`http://localhost:5173`** in your desktop browser and verify **`http://127.0.0.1:8000/docs`** responds.

---

## 4. Customer Demonstration Flow

### Step 4.1 — Login / Registration
- Visit `http://localhost:5173/login`.
- Sign in with a customer Supabase account (or register a new account via **Create Account**, or click **`Sandbox Customer`** for offline sandbox evaluation).
- **Expected Result:** Redirected to `/dashboard` displaying customer reservations, available fleet count, active trips, and live service health badge.

### Step 4.2 — Browse Vehicles (`₹` INR Pricing)
- Click **Available Vehicles** (`/vehicles`).
- Filter by category, powertrain, or **Available only**, and test **Refresh Fleet**.
- **Expected Result:** Vehicle cards display realistic Indian daily rates (`₹1,899/day` – `₹12,500/day`), vehicle availability badges, pickup hub, and separate **Refundable Security Deposit (`₹5,000` – `₹15,000`)**.

### Step 4.3 — Select a Vehicle & Create a Booking
- Click **Select & Book** on an `Available` vehicle (`/vehicles/:vehicleId`).
- Choose Pickup/Return Hubs, Dates, and Times (select today's date + current/upcoming IST window if you plan to test immediate Digital Unlock, or a future date to verify locked-before-window enforcement).
- Review the live **INR Price Breakdown**:
  - Rental Subtotal (`days × ₹rate`)
  - `GST (18%)`
  - `Refundable Security Deposit` (shown separately)
  - `Estimated Payable Total`
- Under **Payment Option**, choose either **`Pay at Pickup`** or **`Demo UPI Payment (Demo Payment – No Real Money Transferred)`** and submit.
- **Expected Result:** Booking is created (`Reserved`), initial payment status is `Pending`, and duplicate overlapping dates on the same vehicle are blocked by backend validation.

### Step 4.4 — Edit or Cancel Before Unlocking
- Open **My Bookings** (`/bookings`) → **View Booking** (`/bookings/:bookingId`).
- Click **Edit Booking** (`EditBookingModal`), extend return date by 1 day or change return hub, and save.
- **Expected Result:** Rental duration, subtotal, 18% GST, payable total, and `Pending` payment amount recalculate immediately. *(Optionally demonstrate **Cancel Booking** with confirmation dialog on a second throwaway reservation; status switches to `Cancelled` and vehicle availability is released.)*

### Step 4.5 — Simulated Mobile Car Unlock & Payment Independence
- Open **Bay & Digital Unlock** (`/bookings/:bookingId/unlock`) or inspect the **Mobile Car Unlock** panel on `/bookings/:bookingId`.
- Also open **Payment & Demo UPI** (`/bookings/:bookingId/payment`):
  1. Notice the clear banner **`Demo Payment – No Real Money Transferred`**.
  2. Click **Simulate UPI Failure** → payment status switches to **`Failed`** with reference `UPI-FAIL-...`.
  3. Click **Simulate UPI Success** → payment status updates to **`Successful`** (`UPI-DEMO-...`) and duplicate payment buttons lock cleanly (`409` duplicate protection).
- Return to `/bookings/:bookingId` or `/unlock` and click **Unlock Car**:
  - If your booking pickup time is in the future (outside pickup window), FastAPI returns **`Access Denied`** with the exact `Asia/Kolkata` (IST) unlock opening time—proving that **paying alone never bypasses pickup eligibility or unlocks the vehicle**.
  - If your booking is within the permitted IST pickup window, simulated unlock succeeds (`Unlocked`) and records the timestamped event in **Unlock History**, while simultaneously **disabling Edit Booking and Cancel Booking** (`Edit Locked` / `Cancel Locked` with explanatory lockout banner).

### Step 4.6 — Pickup Inspection (4-Side Photos + Odometer/Fuel)
- Click **Start Pickup Inspection** (`/bookings/:bookingId/pickup-inspection`).
- Upload all four sides (**Front View**, **Rear View**, **Left Side**, **Right Side**) via **Upload Photo**; test Replace/Remove on one photo and confirm progress reaches `4/4`.
- Refresh the page (`F5`) in Live mode to demonstrate uploaded photos restore automatically from Supabase signed URLs.
- Click **Continue to Pickup Confirmation** (`/pickup-confirmation`), review the **Booking INR Price & Payment Summary**, confirm starting odometer and fuel %, and submit **Confirm Pickup & Unlock Vehicle**.
- **Expected Result:** Booking transitions from `Reserved` → `Active`, baseline metrics & photos are saved, and a `booking.pickup_inspected` / `inspection.completed` event is published.

### Step 4.7 — Return Inspection & AI Damage Comparison
- Open the `Active` booking and click **Start Return Inspection** (`/bookings/:bookingId/return-inspection`).
- Upload 4 return photos:
  - *Scenario A (Clean Match):* Upload matching angle photos of the same car.
  - *Scenario B (Mismatch / Damage Demo):* Intentionally upload a completely different car image on **Rear View** (or an image with a visible mark) to observe immediate `/verify-side` mismatch warning (`Photo does not appear to match the pickup photo for this vehicle side`) and OpenCV visual difference flagging.
- Proceed to **Fuel & Odometer Recording** (`/bookings/:bookingId/return-metrics`), enter higher return odometer (e.g., `+145 km`) and fuel level, review settlement preview, and click **Submit Return & Generate Digital Receipt**.
- Open **AI Visual Diff** (`/bookings/:bookingId/ai-comparison`) and run/view comparison.
- **Expected Result:** Displays pickup vs. return images per side, OpenCV difference percentages, contour bounding boxes (`{x, y, w, h}`), diagnostic notes, and routes elevated/uncertain results to human Admin review.

### Step 4.8 — Digital Return Receipt & Booking History
- Open **View Digital Receipt** (`/bookings/:bookingId/receipt`).
- **Expected Result:** Displays receipt number (`RCP-...`), `IST` timestamp, itemized `Daily Rental Rate`, `Number of Rental Days`, `Base Rental Amount`, `GST (18%)`, mileage/fuel adjustments, `Final Payable Total`, `Payment Method & Status`, `Transaction Reference`, and separate `Refundable Security Deposit` status (`Pending Release` / `Hold Pending Review`), plus **Download TXT** / **Download JSON** buttons.

---

## 5. Admin Demonstration Flow

1. **Admin Login:** Visit `http://localhost:5173/admin/login` (use a Supabase user with `profiles.role = 'admin'`, or click **`Sandbox Admin`**).
2. **Manage Vehicles & INR Tariffs (`/admin`):**
   - Inspect live KPIs (`Total Fleet`, `Active Trips`, `Flagged Returns`, `Settled Revenue`).
   - If any `< ₹500` legacy rows exist, click **`Sync X Low Rate(s) to INR`** (or open **Category INR Rates** to configure category tariffs & deposits).
   - Add a vehicle or change status (`Available` / `Maintenance`) and observe vehicle delete protection if an open reservation exists (`409 Conflict`).
3. **Desk Payment Settlement (`/admin` → Booking Payments & Desk Settlement):**
   - Locate a booking using **Pay at Pickup (`Pending`)** and click **Mark Paid** → status updates to **`Successful`** and reflects in the customer's booking & receipt.
   - Optionally click **Mark Refunded** (`Refunded`) on a settled payment.
4. **Review AI Damage Reports & Inspections (`/admin` → Inspection & Return Review Queue):**
   - Click **Open AI Visual Comparison** or **Compare & Review** on a returned booking.
   - Inspect pickup vs. return 4-side images, OpenCV bounding-box overlays, and quality diagnostics.
   - Record Admin decision (`Approve Clean Return` / `Flag for Damage` / authorize damage charge) and click **Initiate Deposit Release** when cleared.
   - Also inspect **Admin Operations Panels** at the bottom of `/admin` (`Driving Licence Queue`, `Digital Unlock Audit Logs`, `AI Audit Logs`, `RabbitMQ / Integration Events`).

---

## 6. Mobile Responsiveness Demonstration

1. Open Chrome DevTools (`F12` → Toggle Device Toolbar `Ctrl+Shift+M`) and select **iPhone 12 / 390×844** (or open `http://<YOUR-LAN-IP>:5173` on an Android phone per [`README.md` Section 14](README.md#14-mobile-browser-access-instructions)).
2. Navigate through `/vehicles`, `/bookings`, `/bookings/:id/payment`, `/bookings/:id/pickup-inspection`, and `/admin`.
3. **Expected Result:** Responsive single-column cards, wrapped filter bars and payment method buttons, scrollable tables (`table-wrap`), mobile camera/gallery file picker support on photo uploaders, and zero page-level horizontal overflow.

---

## 7. Backend Integration & Health-Check Demonstration

Open a browser tab or run PowerShell against `http://127.0.0.1:8000`:

```powershell
# FastAPI liveness & Supabase database connectivity
Invoke-RestMethod http://127.0.0.1:8000/health
Invoke-RestMethod http://127.0.0.1:8000/health/supabase

# Cloud integrations mode & status (Supabase Storage, Redis, MongoDB Atlas, RabbitMQ CloudAMQP)
Invoke-RestMethod http://127.0.0.1:8000/health/integrations

# Live API latency, counts, alerts & integration diagnostics (no secrets exposed)
Invoke-RestMethod http://127.0.0.1:8000/metrics

# Coexisting GraphQL query alongside REST
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/graphql -ContentType "application/json" -Body '{"query":"{ health { status service } vehicles { id name dailyRate status } }"}'
```

**Expected Result:**
- `/health` → `{"status":"healthy","service":"backend-api",...}`
- `/health/supabase` → `{"status":"connected","database":"Supabase",...}`
- `/health/integrations` & `/metrics` report actual live connection state (`redis_mode`, `mongodb_mode`, `messaging_mode`, `alerts`) cleanly with zero secrets leaked.

---

## 8. Suggested Screenshots & Screen-Recording Sequence

For a 3–4 minute hackathon demo video or judge presentation deck, record in this order:
1. **0:00–0:25 — System Overview & Health:** `/health/integrations` + `/login` screen showing Live API status badge.
2. **0:25–0:55 — Vehicle Catalog & INR Booking Quote:** `/vehicles` cards (`₹` rates + separate deposit) → `/vehicles/:id` breakdown + payment option selection.
3. **0:55–1:25 — Pre-Unlock Booking Edit & Payment Simulation:** `/bookings/:id` edit modal recalculating GST/subtotal → `/bookings/:id/payment` (`Demo Payment – No Real Money Transferred`, Failed → Successful transition) + Unlock still denied outside window.
4. **1:25–2:05 — Pickup Inspection & Simulated Unlock:** `/pickup-inspection` 4-side photo upload + refresh persistence → `/pickup-confirmation` → `/unlock` (within active window) showing unlocked status + locked Edit/Cancel buttons.
5. **2:05–2:50 — Return Inspection & OpenCV Bounding Boxes:** `/return-inspection` (show mismatch alert or damage side) → `/ai-comparison` side-by-side bounding-box highlights → `/receipt` breakdown (`JSON`/`TXT`).
6. **2:50–3:30 — Admin Portal & Mobile View:** `/admin` desk settlement (`Mark Paid`), AI human decision + deposit release, and quick resize to `390×844` mobile layout.

---

## 9. Summary of Expected Results Checklist

| Step | Expected Result |
| :--- | :--- |
| Vehicle Listing & Details | Consistent INR (`₹`) daily rate, days, subtotal, 18% GST, separate refundable deposit, and payable total |
| Pre-Unlock Edit / Cancel | Allowed while `Reserved` & pre-inspection/pre-unlock; immediately locked after pickup start or unlock |
| Pay at Pickup | Booking created with `Pending` status; Admin can mark `Successful` or `Refunded` |
| Demo UPI | Simulates `Failed` (retryable) or `Successful` (`409` blocks duplicates); never transfers real money |
| Vehicle Unlock | Never unlocks from payment click alone; enforces customer ownership + `Asia/Kolkata` pickup window |
| 4-Side Inspection & AI | 4 photos stored in `inspection-photos`; OpenCV generates visual diff %, bounding boxes, and mismatch flags |
| Receipts | Shows full INR fee breakdown, GST, payment method/status/reference, and separate deposit status |

---

## 10. Demo Limitations & Fallback Instructions

- **If Live Supabase Shows Legacy `< ₹500` Rates:** Run [`backend/sql/007_inr_vehicle_pricing_and_payments.sql`](backend/sql/007_inr_vehicle_pricing_and_payments.sql) in Supabase SQL Editor, or sign in as Admin and click **`Sync Low Rate(s) to INR`**, then click **Refresh Fleet** (`?refresh=true` clears Redis cache).
- **If Cloud Services (MongoDB Atlas / Redis Cloud / RabbitMQ) Are Offline or Unconfigured:** FastAPI automatically degrades safely—fleet caching uses in-memory TTL fallback, event streaming records to the local event log, and `/health/integrations` + `/metrics` honestly report fallback/unreachable state without crashing customer flows.
- **If Internet / Supabase Auth Is Unavailable During Live Judging:** Click **`Sandbox Customer`** or **`Sandbox Admin`** on `/login` to run the entire UI workflow offline in **Offline Demo Sandbox** mode (`localStorage`-backed).
- **If Phone Access Fails on LAN:** Confirm PC and phone share the same Wi-Fi subnet, FastAPI runs with `--host 0.0.0.0`, Vite runs with `--host`, Windows Firewall allows ports `8000` & `5173`, and `CORS_ORIGINS` includes the phone origin `http://<PC-IP>:5173`.
