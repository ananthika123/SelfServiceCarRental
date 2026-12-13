
-- FleetPass / Self-Service Car
-- Safe idempotent migration:
-- INR Pricing, GST breakdown, Pre-Unlock Edit/Cancel Lockout & Audit Columns
--
-- IMPORTANT:
-- Review carefully and run manually in Supabase SQL Editor AFTER 001..004.
-- Does NOT drop tables or delete existing user/booking/vehicle data.

-- =========================================================
-- 1. VEHICLE COLUMNS
-- =========================================================

ALTER TABLE public.vehicles
    ADD COLUMN IF NOT EXISTS brand TEXT,
    ADD COLUMN IF NOT EXISTS model TEXT,
    ADD COLUMN IF NOT EXISTS deposit_amount NUMERIC(10, 2) DEFAULT 5000.00;


-- =========================================================
-- 2. BOOKING COLUMNS
-- =========================================================

ALTER TABLE public.bookings
    ADD COLUMN IF NOT EXISTS subtotal_amount NUMERIC(10, 2),
    ADD COLUMN IF NOT EXISTS tax_amount NUMERIC(10, 2) DEFAULT 0.00,
    ADD COLUMN IF NOT EXISTS unlocked_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS cancelled_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS cancellation_reason TEXT;

ALTER TABLE public.bookings
    ALTER COLUMN security_deposit_amount SET DEFAULT 5000.00;


-- =========================================================
-- 3. RECEIPT GST COLUMN
-- =========================================================

ALTER TABLE public.receipts
    ADD COLUMN IF NOT EXISTS tax_amount NUMERIC(10, 2) DEFAULT 0.00;


-- =========================================================
-- 4. BOOKING STATUS CONSTRAINT
-- =========================================================

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'bookings_status_check'
          AND conrelid = 'public.bookings'::regclass
    ) THEN
        ALTER TABLE public.bookings
            DROP CONSTRAINT bookings_status_check;
    END IF;

    ALTER TABLE public.bookings
        ADD CONSTRAINT bookings_status_check
        CHECK (
            status IN (
                'Pending',
                'Confirmed',
                'Ready for Pickup',
                'Reserved',
                'Unlocked',
                'Active',
                'Return Inspection',
                'Completed',
                'Cancelled'
            )
        );
END $$;


-- =========================================================
-- 5. AUTOMATIC UNLOCK TIMESTAMP
-- =========================================================

CREATE OR REPLACE FUNCTION public.mark_booking_unlocked_from_event()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    IF NEW.booking_id IS NOT NULL
       AND (
           NEW.lock_status = 'Unlocked'
           OR NEW.unlock_result IN ('success', 'already_unlocked')
       ) THEN

        UPDATE public.bookings
           SET unlocked_at = COALESCE(
               unlocked_at,
               NEW.unlocked_at,
               NOW()
           )
         WHERE id = NEW.booking_id;

    END IF;

    RETURN NEW;
END;
$$;


DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name = 'vehicle_unlock_events'
    ) THEN

        DROP TRIGGER IF EXISTS trg_mark_booking_unlocked
        ON public.vehicle_unlock_events;

        CREATE TRIGGER trg_mark_booking_unlocked
            AFTER INSERT ON public.vehicle_unlock_events
            FOR EACH ROW
            EXECUTE FUNCTION public.mark_booking_unlocked_from_event();

    END IF;
END $$;


-- =========================================================
-- 6. UPDATE OWN BOOKING RPC
-- =========================================================

CREATE OR REPLACE FUNCTION public.update_own_booking(
    p_booking_id UUID,
    p_pickup_at TIMESTAMPTZ,
    p_return_at TIMESTAMPTZ,
    p_pickup_location TEXT,
    p_return_location TEXT,
    p_days INTEGER,
    p_daily_rate NUMERIC,
    p_subtotal_amount NUMERIC,
    p_tax_amount NUMERIC,
    p_total_amount NUMERIC,
    p_security_deposit_amount NUMERIC
)
RETURNS SETOF public.bookings
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_booking public.bookings%ROWTYPE;
    v_has_unlock BOOLEAN := FALSE;
BEGIN

    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication required';
    END IF;

    SELECT *
      INTO v_booking
      FROM public.bookings
     WHERE id = p_booking_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Booking not found';
    END IF;

    IF v_booking.user_id <> auth.uid()
       AND NOT public.is_admin() THEN
        RAISE EXCEPTION 'Not authorized to modify this booking';
    END IF;

    IF v_booking.status IN (
        'Unlocked',
        'Active',
        'Return Inspection',
        'Completed',
        'Cancelled'
    )
       OR v_booking.unlocked_at IS NOT NULL
       OR v_booking.pickup_inspection IS NOT NULL THEN

        RAISE EXCEPTION
            'Booking cannot be edited after vehicle unlock or cancellation';

    END IF;


    IF EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name = 'vehicle_unlock_events'
    ) THEN

        SELECT EXISTS (
            SELECT 1
            FROM public.vehicle_unlock_events u
            WHERE u.booking_id = p_booking_id
              AND (
                  u.lock_status = 'Unlocked'
                  OR u.unlock_result IN ('success', 'already_unlocked')
              )
        ) INTO v_has_unlock;

        IF v_has_unlock THEN
            RAISE EXCEPTION
                'Booking cannot be edited after the vehicle has been unlocked';
        END IF;

    END IF;


    IF p_return_at <= p_pickup_at THEN
        RAISE EXCEPTION
            'Return date/time must be after pickup date/time';
    END IF;


    IF EXISTS (
        SELECT 1
        FROM public.bookings b
        WHERE b.vehicle_id = v_booking.vehicle_id
          AND b.id <> p_booking_id
          AND b.status NOT IN ('Cancelled', 'Completed')
          AND COALESCE(
              b.pickup_at,
              (b.pickup_date::text || 'T10:00:00Z')::timestamptz
          ) < p_return_at
          AND COALESCE(
              b.return_at,
              (b.return_date::text || 'T10:00:00Z')::timestamptz
          ) > p_pickup_at
    ) THEN

        RAISE EXCEPTION
            'Vehicle already booked for overlapping dates/times';

    END IF;


    RETURN QUERY
    UPDATE public.bookings
       SET pickup_date = (p_pickup_at AT TIME ZONE 'UTC')::date,
           return_date = (p_return_at AT TIME ZONE 'UTC')::date,
           pickup_time = to_char(
               p_pickup_at AT TIME ZONE 'UTC',
               'HH24:MI'
           ),
           return_time = to_char(
               p_return_at AT TIME ZONE 'UTC',
               'HH24:MI'
           ),
           pickup_at = p_pickup_at,
           return_at = p_return_at,
           pickup_hub = COALESCE(
               NULLIF(trim(p_pickup_location), ''),
               pickup_hub
           ),
           pickup_location = COALESCE(
               NULLIF(trim(p_pickup_location), ''),
               pickup_location
           ),
           return_location = COALESCE(
               NULLIF(trim(p_return_location), ''),
               return_location
           ),
           days = GREATEST(1, p_days),
           daily_rate = p_daily_rate,
           subtotal_amount = p_subtotal_amount,
           tax_amount = p_tax_amount,
           total_amount = p_total_amount,
           security_deposit_amount = p_security_deposit_amount
     WHERE id = p_booking_id
     RETURNING *;

END;
$$;


GRANT EXECUTE ON FUNCTION public.update_own_booking(
    UUID,
    TIMESTAMPTZ,
    TIMESTAMPTZ,
    TEXT,
    TEXT,
    INTEGER,
    NUMERIC,
    NUMERIC,
    NUMERIC,
    NUMERIC,
    NUMERIC
) TO authenticated;


-- =========================================================
-- 7. CANCEL OWN BOOKING RPC (CORRECTED)
-- =========================================================

CREATE OR REPLACE FUNCTION public.cancel_own_booking(
    p_booking_id UUID
)
RETURNS public.bookings
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_booking public.bookings%ROWTYPE;
    v_updated public.bookings%ROWTYPE;
    v_has_unlock BOOLEAN := FALSE;

BEGIN

    -- Require authentication
    IF auth.uid() IS NULL THEN
        RAISE EXCEPTION 'Authentication required';
    END IF;


    -- Lock booking row
    SELECT *
      INTO v_booking
      FROM public.bookings
     WHERE id = p_booking_id
     FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Booking not found';
    END IF;


    -- Verify booking ownership or admin permission
    IF v_booking.user_id <> auth.uid()
       AND NOT public.is_admin() THEN

        RAISE EXCEPTION
            'Not authorized to cancel this booking';

    END IF;


    -- Block cancellation after unlock or pickup inspection
    IF v_booking.status IN (
        'Unlocked',
        'Active',
        'Return Inspection',
        'Completed',
        'Cancelled'
    )
       OR v_booking.unlocked_at IS NOT NULL
       OR v_booking.pickup_inspection IS NOT NULL THEN

        RAISE EXCEPTION
            'Booking cannot be cancelled after the vehicle has been unlocked or completed';

    END IF;


    -- Check successful unlock events
    IF EXISTS (
        SELECT 1
        FROM information_schema.tables
        WHERE table_schema = 'public'
          AND table_name = 'vehicle_unlock_events'
    ) THEN

        SELECT EXISTS (
            SELECT 1
            FROM public.vehicle_unlock_events u
            WHERE u.booking_id = p_booking_id
              AND (
                  u.lock_status = 'Unlocked'
                  OR u.unlock_result IN ('success', 'already_unlocked')
              )
        ) INTO v_has_unlock;


        IF v_has_unlock THEN

            RAISE EXCEPTION
                'Booking cannot be cancelled after the vehicle has been unlocked';

        END IF;

    END IF;


    -- Update booking and return the updated row
    UPDATE public.bookings
       SET status = 'Cancelled',
           cancelled_at = COALESCE(cancelled_at, NOW()),
           cancellation_reason = COALESCE(
               cancellation_reason,
               'Cancelled prior to vehicle unlock'
           ),
           updated_at = NOW()
     WHERE id = p_booking_id
     RETURNING * INTO v_updated;


    RETURN v_updated;

END;
$$;


GRANT EXECUTE ON FUNCTION public.cancel_own_booking(UUID)
TO authenticated;


-- =========================================================
-- END OF MIGRATION
-- =========================================================
