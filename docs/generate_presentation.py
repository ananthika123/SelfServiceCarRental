"""Generate the FleetPass Hackathon PowerPoint presentation."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

NAVY = RGBColor(11, 22, 44)
BLUE = RGBColor(37, 99, 235)
SLATE = RGBColor(71, 85, 105)
WHITE = RGBColor(255, 255, 255)

SLIDES = [
    (
        "FleetPass — Self-Service Car Pickup & Return Inspection",
        [
            "Agentic AI & Skills Hackathon Presentation",
            "Eliminating the 40-minute airport rental counter queue with digital keys, 4-side OpenCV visual audits, and automated receipts.",
        ],
    ),
    (
        "1. Business Problem",
        [
            "Customers spend ~40 minutes waiting at airport rental desks for manual ID checks, paperwork, and physical key handover.",
            "Lack of standardized pickup photo baselines leads to return damage disputes.",
            "Manual fleet status updates delay vehicle turnaround and security deposit release.",
        ],
    ),
    (
        "2. Proposed Solution (FleetPass)",
        [
            "Online Driving Licence upload with masked PII & extensible verification provider.",
            "Parking bay guide + short-lived single-use Digital Key unlock (Simulated Smart-Lock Adapter).",
            "Guided 4-side Pickup & Return photography stored in object storage with OpenCV comparison.",
            "Instant return receipt and transparent deposit release workflow.",
        ],
    ),
    (
        "3. End-to-End Application Workflows",
        [
            "1) Register / Login -> Verify Driving Licence (Simulated mode + Manual review option).",
            "2) Browse Vehicles -> Reserve with concurrency-safe overlap protection.",
            "3) Locate Bay -> Request 120s single-use Digital Key -> Unlock Vehicle.",
            "4) 4-Side Pickup Inspection -> Return Inspection -> OpenCV AI Check -> Receipt & Deposit Release.",
        ],
    ),
    (
        "4. System & MFE + BFF Architecture",
        [
            "Modular Frontend MFEs: Main Shell, Customer MFE (Booking, Unlock, Inspection, Receipt), Admin & Fleet Readiness MFE.",
            "Capacitor configuration (capacitor.config.json) for shared-codebase Android & iOS packaging.",
            "FastAPI BFF endpoints (/api/v1/bff/customer-dashboard, /admin-dashboard) + REST + GraphQL (/graphql).",
        ],
    ),
    (
        "5. Dual Database & Caching Strategy",
        [
            "PostgreSQL (Supabase + SQLAlchemy ORM): Profiles/RBAC, Vehicles, Bookings (GIST exclusion overlap guard), Receipts, Licences, Bays.",
            "MongoDB: Flexible inspection documents, OpenCV comparison reports, and AI-human decision audit logs.",
            "Redis / Upstash (60s TTL + automatic invalidation): Fast vehicle catalog & availability responses.",
        ],
    ),
    (
        "6. Event Streaming & CDC Propagation",
        [
            "RabbitMQ Topic Exchange + DLX / DLQ retry topology with local ring-buffer fallback.",
            "Key Events: BookingCreated, DigitalKeyRequested, VehicleUnlocked, ReturnInspectionCompleted, DamageReviewRequired, DepositReleaseRequested, VehicleAvailabilityChanged.",
            "Supabase CDC webhook (/integrations/cdc/supabase) invalidates caches and triggers downstream alerts idempotently.",
        ],
    ),
    (
        "7. Agentic AI Visual Inspection Assistant",
        [
            "OpenCV Visual Difference Engine normalizes lighting and compares pickup vs return photos across 4 sides.",
            "Outputs diff %, bounding anomaly counts, and confidence scores — always labelled Visual Difference Assessment, never definitive damage detection.",
            "Low-confidence or elevated deltas trigger DamageReviewRequired alerts for Fleet Manager sign-off; no automatic AI charging.",
        ],
    ),
    (
        "8. Security Architecture",
        [
            "Supabase Auth JWT verification; backend never trusts frontend-supplied user_id or profile roles.",
            "PostgreSQL RLS + SECURITY DEFINER RPCs lock customer updates and protect deposit/payment fields.",
            "Single-use expiring unlock tokens, masked licence numbers, sliding-window rate limiting, Ruff + Trivy CI scans.",
        ],
    ),
    (
        "9. Observability & System Monitoring",
        [
            "Correlation X-Request-ID & X-Process-Time-Ms latency tracking across every API request.",
            "/health, /health/supabase, /health/integrations, and /metrics tracking unlock/AI/deposit failures.",
            "Docker Compose monitoring profile with Prometheus + Grafana dashboards.",
        ],
    ),
    (
        "10. Cloud Deployment, Scaling & Legacy Integration",
        [
            "Stateless FastAPI containers behind Load Balancer + CDN-hosted React Vite SPA.",
            "GIST database overlap constraints prevent double-booking across multi-worker / multi-pod instances.",
            "Legacy ERP Adapter (/integrations/legacy/fleet-export) bridges on-prem Java/SOAP accounting with idempotent retries.",
        ],
    ),
    (
        "11. Future Enhancements",
        [
            "Integrate OEM connected-car telematics APIs and real hardware BLE/NFC smart-lock units.",
            "Replace simulated KYC/payment adapters with licensed DMV/Stripe Hold-and-Release webhooks.",
            "Fine-tuned multi-angle Vision Transformer model backed by human-reviewed audit datasets.",
        ],
    ),
]


def build_deck(output_path: Path) -> None:
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank_layout = prs.slide_layouts[6]

    for idx, (title, bullets) in enumerate(SLIDES):
        slide = prs.slides.add_slide(blank_layout)

        # Header banner
        banner = slide.shapes.add_shape(
            1, Inches(0), Inches(0), prs.slide_width, Inches(1.45)
        )
        banner.fill.solid()
        banner.fill.fore_color.rgb = NAVY
        banner.line.fill.background()

        accent = slide.shapes.add_shape(
            1, Inches(0), Inches(1.45), prs.slide_width, Inches(0.08)
        )
        accent.fill.solid()
        accent.fill.fore_color.rgb = BLUE
        accent.line.fill.background()

        tb = slide.shapes.add_textbox(Inches(0.75), Inches(0.35), Inches(11.8), Inches(0.9))
        tf = tb.text_frame
        tf.word_wrap = True
        p = tf.paragraphs[0]
        p.text = title
        p.font.size = Pt(28 if idx == 0 else 26)
        p.font.bold = True
        p.font.color.rgb = WHITE

        body = slide.shapes.add_textbox(Inches(0.85), Inches(2.0), Inches(11.6), Inches(4.8))
        btf = body.text_frame
        btf.word_wrap = True
        for b_i, line in enumerate(bullets):
            bp = btf.paragraphs[0] if b_i == 0 else btf.add_paragraph()
            bp.text = f"•  {line}" if idx > 0 else line
            bp.font.size = Pt(20)
            bp.font.color.rgb = SLATE
            bp.space_after = Pt(16)

    prs.save(output_path)


if __name__ == "__main__":
    out = Path(__file__).resolve().parent / "FleetPass_Hackathon_Presentation.pptx"
    build_deck(out)
    print(f"Generated presentation: {out}")
