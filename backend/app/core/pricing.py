"""Centralized Indian Rupee (INR) pricing, tax, category rates, and security deposit rules."""

from __future__ import annotations

from dataclasses import dataclass
from threading import Lock

CURRENCY_CODE = "INR"
CURRENCY_SYMBOL = "₹"
GST_RATE = 0.18
INCLUDED_KM_PER_DAY = 200
EXTRA_KM_RATE_INR = 12.0
FUEL_TOLERANCE_PCT = 5
REFUEL_RATE_PER_PCT_INR = 45.0
PLATFORM_SERVICE_FEE_INR = 199.0
DEFAULT_SECURITY_DEPOSIT_INR = 5000.0

CATEGORY_SECURITY_DEPOSITS_INR: dict[str, float] = {
    "Hatchback": 5000.0,
    "Compact": 5000.0,
    "Sedan": 5000.0,
    "Executive Sedan": 7500.0,
    "Compact SUV": 6000.0,
    "SUV": 7500.0,
    "Midsize SUV": 10000.0,
    "Mid-Size SUV": 7500.0,
    "Luxury SUV": 15000.0,
    "Electric SUV": 8000.0,
    "Electric": 8000.0,
    "EV": 8000.0,
    "Hybrid": 8000.0,
}

DEFAULT_CATEGORY_DAILY_RATES_INR: dict[str, float] = {
    "Hatchback": 1999.0,
    "Compact": 4200.0,
    "Sedan": 2999.0,
    "Executive Sedan": 6800.0,
    "Compact SUV": 2799.0,
    "SUV": 3699.0,
    "Midsize SUV": 8500.0,
    "Mid-Size SUV": 4499.0,
    "Luxury SUV": 12500.0,
    "Electric SUV": 3599.0,
    "Electric": 7500.0,
    "Hybrid": 6500.0,
}

LEGACY_MODEL_DAILY_RATES_INR: dict[str, float] = {
    "Porsche Macan S": 12500.0,
    "Lexus NX 350h": 8500.0,
    "Volvo XC60 Recharge": 9200.0,
    "Polestar 2 Long Range": 7500.0,
    "Volkswagen Golf GTI": 4200.0,
    "BMW 330i xDrive": 6800.0,
}

_PRICING_LOCK = Lock()
_RUNTIME_CATEGORY_RATES = dict(DEFAULT_CATEGORY_DAILY_RATES_INR)
_RUNTIME_CATEGORY_DEPOSITS = dict(CATEGORY_SECURITY_DEPOSITS_INR)


@dataclass(frozen=True)
class BookingQuote:
    days: int
    daily_rate: float
    subtotal_amount: float
    tax_amount: float
    total_amount: float
    security_deposit_amount: float


def get_category_pricing_rules() -> list[dict[str, float | str]]:
    """Return all admin-configurable INR category daily rates and refundable deposits."""
    with _PRICING_LOCK:
        categories = sorted(
            set(_RUNTIME_CATEGORY_RATES.keys()) | set(_RUNTIME_CATEGORY_DEPOSITS.keys())
        )
        return [
            {
                "category": cat,
                "daily_rate": _RUNTIME_CATEGORY_RATES.get(cat, 2999.0),
                "deposit_amount": _RUNTIME_CATEGORY_DEPOSITS.get(
                    cat, DEFAULT_SECURITY_DEPOSIT_INR
                ),
            }
            for cat in categories
        ]


def update_category_pricing_rule(
    category: str, daily_rate: float, deposit_amount: float | None = None
) -> dict[str, float | str]:
    """Update runtime INR rate (and optional deposit) for a vehicle category."""
    cat = category.strip()
    with _PRICING_LOCK:
        _RUNTIME_CATEGORY_RATES[cat] = round(float(daily_rate), 2)
        if deposit_amount is not None and float(deposit_amount) > 0:
            _RUNTIME_CATEGORY_DEPOSITS[cat] = round(float(deposit_amount), 2)
        return {
            "category": cat,
            "daily_rate": _RUNTIME_CATEGORY_RATES[cat],
            "deposit_amount": _RUNTIME_CATEGORY_DEPOSITS.get(
                cat, DEFAULT_SECURITY_DEPOSIT_INR
            ),
        }


def resolve_recommended_inr_rate(name: str | None, category: str | None) -> float:
    """Resolve a sensible Indian daily rental rate in INR for a vehicle name/category."""
    clean_name = (name or "").strip()
    for model_name, rate in LEGACY_MODEL_DAILY_RATES_INR.items():
        if model_name.lower() == clean_name.lower():
            return rate
    clean_cat = (category or "").strip()
    with _PRICING_LOCK:
        if clean_cat in _RUNTIME_CATEGORY_RATES:
            return _RUNTIME_CATEGORY_RATES[clean_cat]
        lower = clean_cat.lower()
        for key, rate in _RUNTIME_CATEGORY_RATES.items():
            if key.lower() in lower:
                return rate
    return 2999.0


def resolve_security_deposit_inr(
    category: str | None, explicit_deposit: float | None = None
) -> float:
    """Resolve the refundable INR security deposit for a vehicle category or explicit override."""
    if explicit_deposit is not None and float(explicit_deposit) > 0:
        return round(float(explicit_deposit), 2)
    if not category:
        return DEFAULT_SECURITY_DEPOSIT_INR
    normalized = category.strip()
    with _PRICING_LOCK:
        if normalized in _RUNTIME_CATEGORY_DEPOSITS:
            return _RUNTIME_CATEGORY_DEPOSITS[normalized]
        lower = normalized.lower()
        for key, value in _RUNTIME_CATEGORY_DEPOSITS.items():
            if key.lower() in lower:
                return value
    return DEFAULT_SECURITY_DEPOSIT_INR


def compute_booking_quote(
    daily_rate: float,
    days: int,
    *,
    category: str | None = None,
    explicit_deposit: float | None = None,
) -> BookingQuote:
    """Compute rental subtotal, 18% GST, total payable, and security deposit in INR."""
    safe_days = max(1, int(days))
    safe_rate = round(float(daily_rate), 2)
    subtotal = round(safe_rate * safe_days, 2)
    tax = round(subtotal * GST_RATE, 2)
    total = round(subtotal + tax, 2)
    deposit = resolve_security_deposit_inr(category, explicit_deposit)
    return BookingQuote(
        days=safe_days,
        daily_rate=safe_rate,
        subtotal_amount=subtotal,
        tax_amount=tax,
        total_amount=total,
        security_deposit_amount=deposit,
    )


def format_inr(amount: float | int) -> str:
    """Format a numeric INR amount cleanly for text receipts and summaries."""
    value = round(float(amount or 0), 2)
    if value.is_integer():
        return f"INR {int(value):,}"
    return f"INR {value:,.2f}"
