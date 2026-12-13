-- =============================================================================
-- FleetPass Safe Migration (007): Realistic Indian INR Vehicle Pricing & Payments
-- Run manually in Supabase SQL Editor AFTER 001..006.
--
-- Features:
--   1. Updates any legacy low-number (< 500) vehicle rates in `public.vehicles`
--      to realistic Indian Rupee (INR) daily tariffs & refundable deposits
--      WITHOUT altering vehicle `status`, `is_available`, or existing `bookings`.
--   2. Creates / aligns `public.payments` with unique per-booking payment record
--      constraint (prevents duplicate payment rows), Pay at Pickup & Demo UPI
--      methods, and statuses ('Pending', 'Successful', 'Failed', 'Refunded').
--   3. Adds `payment_method`, `payment_status`, `transaction_reference` to
--      `public.bookings` and `public.receipts` for end-to-end display sync.
-- =============================================================================

-- 0. Ensure pricing/deposit columns exist on `public.vehicles` before backfilling
ALTER TABLE public.vehicles
    ADD COLUMN IF NOT EXISTS daily_rate NUMERIC(10, 2),
    ADD COLUMN IF NOT EXISTS price_per_day NUMERIC(10, 2),
    ADD COLUMN IF NOT EXISTS deposit_amount NUMERIC(10, 2) DEFAULT 5000.00;

-- 1. Upgrade legacy low-number rates (< 500) to realistic Indian INR rates safely
UPDATE public.vehicles
SET
    daily_rate = CASE
        WHEN lower(name) = 'porsche macan s' THEN 12500.00
        WHEN lower(name) = 'lexus nx 350h' THEN 8500.00
        WHEN lower(name) = 'volvo xc60 recharge' THEN 9200.00
        WHEN lower(name) = 'bmw 330i xdrive' THEN 6800.00
        WHEN lower(name) = 'polestar 2 long range' THEN 7500.00
        WHEN lower(name) = 'volkswagen golf gti' THEN 4200.00
        WHEN lower(category) LIKE '%luxury%' THEN 12500.00
        WHEN lower(category) LIKE '%midsize%' THEN 8500.00
        WHEN lower(category) LIKE '%executive%' THEN 6800.00
        WHEN lower(category) = 'electric' THEN 7500.00
        WHEN lower(category) LIKE '%electric suv%' THEN 3599.00
        WHEN lower(category) = 'compact' THEN 4200.00
        WHEN lower(category) = 'hatchback' THEN 1999.00
        WHEN lower(category) = 'sedan' THEN 2999.00
        ELSE 3699.00
    END,
    price_per_day = CASE
        WHEN lower(name) = 'porsche macan s' THEN 12500.00
        WHEN lower(name) = 'lexus nx 350h' THEN 8500.00
        WHEN lower(name) = 'volvo xc60 recharge' THEN 9200.00
        WHEN lower(name) = 'bmw 330i xdrive' THEN 6800.00
        WHEN lower(name) = 'polestar 2 long range' THEN 7500.00
        WHEN lower(name) = 'volkswagen golf gti' THEN 4200.00
        WHEN lower(category) LIKE '%luxury%' THEN 12500.00
        WHEN lower(category) LIKE '%midsize%' THEN 8500.00
        WHEN lower(category) LIKE '%executive%' THEN 6800.00
        WHEN lower(category) = 'electric' THEN 7500.00
        WHEN lower(category) LIKE '%electric suv%' THEN 3599.00
        WHEN lower(category) = 'compact' THEN 4200.00
        WHEN lower(category) = 'hatchback' THEN 1999.00
        WHEN lower(category) = 'sedan' THEN 2999.00
        ELSE 3699.00
    END,
    deposit_amount = CASE
        WHEN lower(category) LIKE '%luxury%' THEN 15000.00
        WHEN lower(category) LIKE '%midsize%' THEN 10000.00
        WHEN lower(category) LIKE '%electric%' THEN 8000.00
        WHEN lower(category) LIKE '%executive%' OR lower(category) LIKE '%suv%' THEN 7500.00
        WHEN lower(category) LIKE '%compact suv%' THEN 6000.00
        ELSE 5000.00
    END
WHERE COALESCE(daily_rate, price_per_day, 0) < 500;

-- 2. Add payment tracking columns to bookings and receipts cleanly
ALTER TABLE public.bookings
    ADD COLUMN IF NOT EXISTS payment_method TEXT DEFAULT 'Pay at Pickup',
    ADD COLUMN IF NOT EXISTS payment_status TEXT DEFAULT 'Pending',
    ADD COLUMN IF NOT EXISTS transaction_reference TEXT;

ALTER TABLE public.receipts
    ADD COLUMN IF NOT EXISTS subtotal_amount NUMERIC(10, 2) DEFAULT 0.00,
    ADD COLUMN IF NOT EXISTS payment_method TEXT DEFAULT 'Pay at Pickup',
    ADD COLUMN IF NOT EXISTS transaction_reference TEXT;

-- 3. Create or align `public.payments` table (1 active payment record per booking)
CREATE TABLE IF NOT EXISTS public.payments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    booking_id UUID UNIQUE NOT NULL REFERENCES public.bookings(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
    payment_method TEXT NOT NULL CHECK (payment_method IN ('Pay at Pickup', 'Demo UPI')),
    payment_status TEXT NOT NULL DEFAULT 'Pending' CHECK (payment_status IN ('Pending', 'Successful', 'Failed', 'Refunded')),
    amount NUMERIC(10, 2) NOT NULL CHECK (amount >= 0),
    security_deposit_amount NUMERIC(10, 2) NOT NULL DEFAULT 5000.00,
    currency TEXT NOT NULL DEFAULT 'INR',
    payment_mode TEXT NOT NULL DEFAULT 'simulated',
    transaction_reference TEXT NOT NULL,
    upi_id TEXT,
    notes TEXT,
    paid_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_payments_user_id ON public.payments(user_id);
CREATE INDEX IF NOT EXISTS idx_payments_status ON public.payments(payment_status);

ALTER TABLE public.payments ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.payments FROM anon;
GRANT SELECT, INSERT, UPDATE ON public.payments TO authenticated;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'payments' AND policyname = 'payments_select_own_or_admin'
    ) THEN
        CREATE POLICY payments_select_own_or_admin ON public.payments
            FOR SELECT TO authenticated
            USING (user_id = auth.uid() OR public.is_fleet_or_admin());
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'payments' AND policyname = 'payments_insert_own_or_admin'
    ) THEN
        CREATE POLICY payments_insert_own_or_admin ON public.payments
            FOR INSERT TO authenticated
            WITH CHECK (
                public.is_fleet_or_admin()
                OR (
                    user_id = auth.uid()
                    AND payment_status IN ('Pending', 'Successful', 'Failed')
                    AND EXISTS (
                        SELECT 1 FROM public.bookings b
                        WHERE b.id = booking_id AND b.user_id = auth.uid()
                    )
                )
            );
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'payments' AND policyname = 'payments_update_own_or_admin'
    ) THEN
        CREATE POLICY payments_update_own_or_admin ON public.payments
            FOR UPDATE TO authenticated
            USING (user_id = auth.uid() OR public.is_fleet_or_admin())
            WITH CHECK (
                public.is_fleet_or_admin()
                OR (
                    user_id = auth.uid()
                    AND payment_status IN ('Pending', 'Successful', 'Failed')
                )
            );
    END IF;
END $$;
