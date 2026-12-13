-- =============================================================================
-- Self-Service Car Pickup & Return Inspection App (FleetPass)
-- Non-Destructive Schema, Security, RLS, Constraints & Storage Migration (001)
--
-- Safety & Audit Guarantees:
--   1. Never drops or recreates existing tables (`profiles`, `vehicles`,
--      `bookings`, `receipts`) or existing records.
--   2. Safe for an already-populated live database AND a fresh database:
--      - Newly aligned columns are added nullable WITHOUT masking defaults
--        first, backfilled from legacy columns, then given defaults/NOT NULL.
--   3. Preserves existing public `vehicles` SELECT policies.
--   4. Removes conflicting permissive RLS policies across `profiles`,
--      `vehicles` (write ops), `bookings`, and `receipts`.
--   5. Prevents customers from modifying booking ownership, pricing, dates,
--      status, or inspection payloads directly on `public.bookings`; routes
--      customer cancellation/inspections/receipt generation and admin status/
--      receipt reviews through hardened `SECURITY DEFINER` RPCs.
--   6. Never marks `security_deposit_status = 'Released'`,
--      `payment_status = 'Paid'`, or `review_status = 'Approved'` merely
--      because a receipt was generated.
--   7. Verifies both existing unique constraints and unique indexes before
--      creating constraints, and raises clear migration errors on duplicates
--      or overlapping active bookings instead of silently skipping.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. PROFILES TABLE (aligned with Supabase Auth users)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.profiles (
  id uuid PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
  email text,
  full_name text,
  role text NOT NULL DEFAULT 'customer',
  tier text DEFAULT 'FleetPass Member',
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Non-destructive column alignment for pre-existing `profiles` tables
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS email text;
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS full_name text;
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS role text;
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS tier text;
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS created_at timestamptz;
ALTER TABLE public.profiles ADD COLUMN IF NOT EXISTS updated_at timestamptz;

UPDATE public.profiles
SET
  role = COALESCE(NULLIF(trim(role), ''), 'customer'),
  tier = COALESCE(NULLIF(trim(tier), ''), 'FleetPass Member'),
  created_at = COALESCE(created_at, now()),
  updated_at = COALESCE(updated_at, created_at, now())
WHERE role IS NULL OR trim(role) = '' OR tier IS NULL OR created_at IS NULL OR updated_at IS NULL;

ALTER TABLE public.profiles ALTER COLUMN role SET DEFAULT 'customer';
ALTER TABLE public.profiles ALTER COLUMN role SET NOT NULL;
ALTER TABLE public.profiles ALTER COLUMN tier SET DEFAULT 'FleetPass Member';
ALTER TABLE public.profiles ALTER COLUMN created_at SET DEFAULT now();
ALTER TABLE public.profiles ALTER COLUMN created_at SET NOT NULL;
ALTER TABLE public.profiles ALTER COLUMN updated_at SET DEFAULT now();
ALTER TABLE public.profiles ALTER COLUMN updated_at SET NOT NULL;

ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;

-- Restrict direct table privileges: `anon` must never read/write profiles
REVOKE ALL ON public.profiles FROM anon;
REVOKE DELETE ON public.profiles FROM authenticated;
GRANT SELECT, INSERT, UPDATE ON public.profiles TO authenticated;

-- -----------------------------------------------------------------------------
-- 2. VEHICLES TABLE (aligns legacy/Supabase names with backend/frontend names)
--    Existing columns supported: id, name, brand, model, category,
--    transmission, fuel_type, seats, price_per_day, registration_number,
--    is_available, image_url, created_at.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.vehicles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL,
  brand text,
  model text,
  year integer NOT NULL DEFAULT 2025,
  category text NOT NULL DEFAULT 'Sedan',
  transmission text NOT NULL DEFAULT 'Automatic',
  fuel_type text NOT NULL DEFAULT 'Petrol',
  seats integer NOT NULL DEFAULT 5,
  price_per_day numeric(10, 2),
  daily_rate numeric(10, 2),
  hub text NOT NULL DEFAULT 'Terminal A · Bay 01',
  registration_number text,
  plate text,
  odometer_km integer NOT NULL DEFAULT 0,
  fuel_level integer NOT NULL DEFAULT 100,
  is_available boolean NOT NULL DEFAULT true,
  status text NOT NULL DEFAULT 'Available',
  image_url text,
  powertrain text,
  efficiency text,
  features jsonb NOT NULL DEFAULT '[]'::jsonb,
  description text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Add missing columns nullable & WITHOUT defaults first so pre-existing
-- `is_available = false` rows are never masked by a newly added `DEFAULT 'Available'`.
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS name text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS brand text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS model text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS year integer;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS category text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS transmission text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS fuel_type text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS seats integer;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS price_per_day numeric(10, 2);
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS daily_rate numeric(10, 2);
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS hub text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS registration_number text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS plate text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS odometer_km integer;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS fuel_level integer;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS is_available boolean;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS status text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS image_url text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS powertrain text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS efficiency text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS features jsonb;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS description text;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS created_at timestamptz;
ALTER TABLE public.vehicles ADD COLUMN IF NOT EXISTS updated_at timestamptz;

-- Safely backfill alias and availability columns on pre-existing rows while
-- preserving all existing vehicle details and accurately mapping `is_available = false`.
UPDATE public.vehicles
SET
  name = COALESCE(NULLIF(trim(name), ''), NULLIF(trim(concat_ws(' ', brand, model)), ''), 'Fleet Vehicle'),
  brand = COALESCE(NULLIF(trim(brand), ''), NULLIF(split_part(trim(COALESCE(name, 'Fleet Vehicle')), ' ', 1), '')),
  model = COALESCE(
    NULLIF(trim(model), ''),
    NULLIF(trim(regexp_replace(trim(COALESCE(name, 'Fleet Vehicle')), '^\S+\s*', '')), ''),
    COALESCE(NULLIF(trim(name), ''), 'Vehicle')
  ),
  year = COALESCE(year, 2025),
  category = COALESCE(NULLIF(trim(category), ''), 'Sedan'),
  transmission = COALESCE(NULLIF(trim(transmission), ''), 'Automatic'),
  fuel_type = COALESCE(NULLIF(trim(fuel_type), ''), 'Petrol'),
  seats = COALESCE(seats, 5),
  daily_rate = COALESCE(daily_rate, price_per_day, 85.00),
  price_per_day = COALESCE(price_per_day, daily_rate, 85.00),
  hub = COALESCE(NULLIF(trim(hub), ''), 'Terminal A · Bay 01'),
  plate = COALESCE(NULLIF(trim(plate), ''), NULLIF(trim(registration_number), '')),
  registration_number = COALESCE(NULLIF(trim(registration_number), ''), NULLIF(trim(plate), '')),
  odometer_km = COALESCE(odometer_km, 0),
  fuel_level = COALESCE(fuel_level, 100),
  status = CASE
    WHEN NULLIF(trim(status), '') IS NULL THEN
      CASE WHEN is_available IS FALSE THEN 'Unavailable' ELSE 'Available' END
    WHEN is_available IS FALSE AND status = 'Available' THEN 'Unavailable'
    ELSE status
  END,
  is_available = CASE
    WHEN is_available IS NOT NULL THEN is_available
    ELSE (COALESCE(NULLIF(trim(status), ''), 'Available') = 'Available')
  END,
  features = COALESCE(features, '[]'::jsonb),
  created_at = COALESCE(created_at, now()),
  updated_at = COALESCE(updated_at, created_at, now())
WHERE
  name IS NULL OR trim(name) = ''
  OR brand IS NULL OR trim(brand) = ''
  OR model IS NULL OR trim(model) = ''
  OR year IS NULL
  OR category IS NULL OR trim(category) = ''
  OR transmission IS NULL OR trim(transmission) = ''
  OR fuel_type IS NULL OR trim(fuel_type) = ''
  OR seats IS NULL
  OR daily_rate IS NULL
  OR price_per_day IS NULL
  OR hub IS NULL OR trim(hub) = ''
  OR (plate IS NULL AND NULLIF(trim(registration_number), '') IS NOT NULL)
  OR (registration_number IS NULL AND NULLIF(trim(plate), '') IS NOT NULL)
  OR trim(plate) = ''
  OR trim(registration_number) = ''
  OR odometer_km IS NULL
  OR fuel_level IS NULL
  OR status IS NULL OR trim(status) = ''
  OR is_available IS NULL
  OR (is_available IS FALSE AND status = 'Available')
  OR features IS NULL
  OR created_at IS NULL
  OR updated_at IS NULL;

-- Apply defaults and NOT NULL constraints AFTER backfill
ALTER TABLE public.vehicles ALTER COLUMN year SET DEFAULT 2025;
ALTER TABLE public.vehicles ALTER COLUMN year SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN category SET DEFAULT 'Sedan';
ALTER TABLE public.vehicles ALTER COLUMN category SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN transmission SET DEFAULT 'Automatic';
ALTER TABLE public.vehicles ALTER COLUMN transmission SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN fuel_type SET DEFAULT 'Petrol';
ALTER TABLE public.vehicles ALTER COLUMN fuel_type SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN seats SET DEFAULT 5;
ALTER TABLE public.vehicles ALTER COLUMN seats SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN hub SET DEFAULT 'Terminal A · Bay 01';
ALTER TABLE public.vehicles ALTER COLUMN hub SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN odometer_km SET DEFAULT 0;
ALTER TABLE public.vehicles ALTER COLUMN odometer_km SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN fuel_level SET DEFAULT 100;
ALTER TABLE public.vehicles ALTER COLUMN fuel_level SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN is_available SET DEFAULT true;
ALTER TABLE public.vehicles ALTER COLUMN is_available SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN status SET DEFAULT 'Available';
ALTER TABLE public.vehicles ALTER COLUMN status SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN features SET DEFAULT '[]'::jsonb;
ALTER TABLE public.vehicles ALTER COLUMN features SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN created_at SET DEFAULT now();
ALTER TABLE public.vehicles ALTER COLUMN created_at SET NOT NULL;
ALTER TABLE public.vehicles ALTER COLUMN updated_at SET DEFAULT now();
ALTER TABLE public.vehicles ALTER COLUMN updated_at SET NOT NULL;

-- Ensure a non-partial, immediate, single-key-column UNIQUE constraint or index
-- exists on `vehicles(plate)` so `ON CONFLICT (plate)` in seed scripts works
-- safely. Inspects only actual key columns (`indnkeyatts = 1` + `indkey[0]`),
-- excluding `INCLUDE` columns, partial indexes, and expression indexes.
DO $$
DECLARE
  v_dup_plates text;
  v_has_unique boolean;
BEGIN
  SELECT EXISTS (
    SELECT 1
    FROM pg_constraint c
    JOIN pg_attribute a
      ON a.attrelid = c.conrelid
     AND a.attnum = c.conkey[1]
    WHERE c.conrelid = 'public.vehicles'::regclass
      AND c.contype IN ('u', 'p')
      AND array_length(c.conkey, 1) = 1
      AND a.attname = 'plate'
      AND NOT a.attisdropped
      AND NOT c.condeferrable
  ) OR EXISTS (
    SELECT 1
    FROM pg_index i
    JOIN pg_attribute a
      ON a.attrelid = i.indrelid
     AND a.attnum = i.indkey[0]
    WHERE i.indrelid = 'public.vehicles'::regclass
      AND i.indisunique
      AND i.indisvalid
      AND i.indisready
      AND i.indimmediate
      AND i.indpred IS NULL
      AND i.indexprs IS NULL
      AND i.indnkeyatts = 1
      AND a.attname = 'plate'
      AND NOT a.attisdropped
  ) INTO v_has_unique;

  IF NOT v_has_unique THEN
    SELECT string_agg(plate || ' (' || cnt || 'x)', ', ')
    INTO v_dup_plates
    FROM (
      SELECT plate, count(*) AS cnt
      FROM public.vehicles
      WHERE plate IS NOT NULL
      GROUP BY plate
      HAVING count(*) > 1
    ) d;

    IF v_dup_plates IS NOT NULL THEN
      RAISE EXCEPTION 'Migration halted: duplicate vehicles.plate values prevent creating unique constraint: %', v_dup_plates;
    END IF;

    ALTER TABLE public.vehicles ADD CONSTRAINT vehicles_plate_unique UNIQUE (plate);
  END IF;
END $$;

-- Keep `price_per_day`/`daily_rate`, `registration_number`/`plate`,
-- `is_available`/`status`, and `brand`/`model`/`name` synchronized on every write.
CREATE OR REPLACE FUNCTION public.sync_vehicle_column_aliases()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
  IF NEW.name IS NULL AND (NEW.brand IS NOT NULL OR NEW.model IS NOT NULL) THEN
    NEW.name := trim(concat_ws(' ', NEW.brand, NEW.model));
  END IF;
  IF NEW.brand IS NULL AND NEW.name IS NOT NULL THEN
    NEW.brand := split_part(trim(NEW.name), ' ', 1);
  END IF;
  IF NEW.model IS NULL AND NEW.name IS NOT NULL THEN
    NEW.model := COALESCE(
      NULLIF(trim(regexp_replace(trim(NEW.name), '^\S+\s*', '')), ''),
      NEW.name
    );
  END IF;

  IF TG_OP = 'INSERT' THEN
    NEW.daily_rate := COALESCE(NEW.daily_rate, NEW.price_per_day, 85.00);
    NEW.price_per_day := COALESCE(NEW.price_per_day, NEW.daily_rate);
    NEW.plate := COALESCE(NULLIF(trim(NEW.plate), ''), NULLIF(trim(NEW.registration_number), ''));
    NEW.registration_number := COALESCE(NULLIF(trim(NEW.registration_number), ''), NEW.plate);

    -- Column defaults (`status DEFAULT 'Available'`, `is_available DEFAULT true`)
    -- are applied before BEFORE INSERT triggers run. Never allow `is_available = false`
    -- (when `status` was omitted or defaulted to 'Available') to keep `status = 'Available'`,
    -- and keep `is_available = false` when an unavailable `status` is supplied.
    NEW.status := NULLIF(trim(NEW.status), '');
    IF NEW.status IS NULL THEN
      NEW.status := CASE WHEN NEW.is_available IS FALSE THEN 'Unavailable' ELSE 'Available' END;
    ELSIF NEW.status = 'Available' AND NEW.is_available IS FALSE THEN
      NEW.status := 'Unavailable';
    END IF;

    NEW.is_available := (NEW.status = 'Available') AND (NEW.is_available IS NOT FALSE);
  ELSE
    IF NEW.daily_rate IS DISTINCT FROM OLD.daily_rate AND NEW.daily_rate IS NOT NULL THEN
      NEW.price_per_day := NEW.daily_rate;
    ELSIF NEW.price_per_day IS DISTINCT FROM OLD.price_per_day AND NEW.price_per_day IS NOT NULL THEN
      NEW.daily_rate := NEW.price_per_day;
    END IF;

    IF NEW.plate IS DISTINCT FROM OLD.plate AND NEW.plate IS NOT NULL THEN
      NEW.registration_number := NEW.plate;
    ELSIF NEW.registration_number IS DISTINCT FROM OLD.registration_number AND NEW.registration_number IS NOT NULL THEN
      NEW.plate := NEW.registration_number;
    END IF;

    IF NEW.status IS DISTINCT FROM OLD.status AND NULLIF(trim(NEW.status), '') IS NOT NULL THEN
      NEW.is_available := (NEW.status = 'Available');
    ELSIF NEW.is_available IS DISTINCT FROM OLD.is_available AND NEW.is_available IS NOT NULL THEN
      NEW.status := CASE
        WHEN NEW.is_available THEN 'Available'
        WHEN OLD.status IN ('Maintenance', 'Booked', 'Active', 'Unavailable') THEN OLD.status
        ELSE 'Unavailable'
      END;
    ELSIF NEW.status = 'Available' AND NEW.is_available IS FALSE THEN
      NEW.status := 'Unavailable';
    END IF;
  END IF;

  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_vehicle_column_aliases ON public.vehicles;
CREATE TRIGGER trg_sync_vehicle_column_aliases
  BEFORE INSERT OR UPDATE ON public.vehicles
  FOR EACH ROW
  EXECUTE FUNCTION public.sync_vehicle_column_aliases();

ALTER TABLE public.vehicles ENABLE ROW LEVEL SECURITY;
REVOKE INSERT, UPDATE, DELETE ON public.vehicles FROM anon;
GRANT SELECT ON public.vehicles TO anon, authenticated;
GRANT INSERT, UPDATE, DELETE ON public.vehicles TO authenticated;

-- -----------------------------------------------------------------------------
-- 3. BOOKINGS TABLE (stores inspection metadata & Storage photo references only)
--    Existing live columns supported: id, user_id, vehicle_id, pickup_location,
--    return_location, pickup_at, return_at, status DEFAULT 'reserved',
--    total_amount DEFAULT 0, security_deposit DEFAULT 0, created_at.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.bookings (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_code text UNIQUE NOT NULL,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  vehicle_id uuid NOT NULL REFERENCES public.vehicles(id) ON DELETE RESTRICT,
  customer_name text,
  customer_email text,
  pickup_at timestamptz,
  return_at timestamptz,
  pickup_date date NOT NULL,
  return_date date NOT NULL,
  pickup_time text NOT NULL DEFAULT '10:00',
  return_time text NOT NULL DEFAULT '10:00',
  days integer NOT NULL DEFAULT 1,
  daily_rate numeric(10, 2) NOT NULL DEFAULT 0,
  total_amount numeric(10, 2) NOT NULL DEFAULT 0,
  security_deposit numeric(10, 2) NOT NULL DEFAULT 250.00,
  security_deposit_amount numeric(10, 2) NOT NULL DEFAULT 250.00,
  pickup_hub text NOT NULL DEFAULT 'Main Hub',
  pickup_location text,
  return_location text,
  status text NOT NULL DEFAULT 'Reserved',
  pickup_code text NOT NULL,
  pickup_inspection jsonb,
  return_inspection jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- Add columns nullable WITHOUT defaults first so legacy `pickup_at`, `return_at`,
-- `total_amount`, and `security_deposit` are never masked before backfill.
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS booking_code text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS user_id uuid REFERENCES auth.users(id) ON DELETE CASCADE;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS vehicle_id uuid REFERENCES public.vehicles(id) ON DELETE RESTRICT;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS customer_name text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS customer_email text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS pickup_at timestamptz;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS return_at timestamptz;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS pickup_date date;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS return_date date;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS pickup_time text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS return_time text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS days integer;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS daily_rate numeric(10, 2);
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS total_amount numeric(10, 2);
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS pickup_hub text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS pickup_location text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS return_location text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS security_deposit numeric(10, 2);
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS security_deposit_amount numeric(10, 2);
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS status text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS pickup_code text;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS pickup_inspection jsonb;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS return_inspection jsonb;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS created_at timestamptz;
ALTER TABLE public.bookings ADD COLUMN IF NOT EXISTS updated_at timestamptz;

-- Drop legacy `bookings` CHECK constraints on `status` (e.g. lowercase
-- `bookings_status_check` requiring 'reserved') BEFORE backfilling to Title Case.
DO $$
DECLARE
  v_chk record;
BEGIN
  FOR v_chk IN
    SELECT c.conname
    FROM pg_constraint c
    JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
    WHERE c.conrelid = 'public.bookings'::regclass
      AND c.contype = 'c'
      AND a.attname = 'status'
  LOOP
    EXECUTE format('ALTER TABLE public.bookings DROP CONSTRAINT IF EXISTS %I', v_chk.conname);
  END LOOP;
END $$;

-- Backfill pre-existing bookings rows safely without discarding existing totals,
-- deposits, timestamps, or location values.
WITH computed AS (
  SELECT
    b.id,
    COALESCE(
      b.pickup_at,
      ((COALESCE(b.pickup_date, (COALESCE(b.created_at, now()) AT TIME ZONE 'UTC')::date)::text
        || ' ' ||
        CASE
          WHEN NULLIF(trim(b.pickup_time), '') ~ '^\d{2}:\d{2}(:\d{2})?$' THEN trim(b.pickup_time)
          ELSE '10:00'
        END)::timestamp AT TIME ZONE 'UTC')
    ) AS eff_pickup_at,
    COALESCE(
      b.return_at,
      ((COALESCE(b.return_date, ((COALESCE(b.created_at, now()) AT TIME ZONE 'UTC')::date + 1))::text
        || ' ' ||
        CASE
          WHEN NULLIF(trim(b.return_time), '') ~ '^\d{2}:\d{2}(:\d{2})?$' THEN trim(b.return_time)
          ELSE '10:00'
        END)::timestamp AT TIME ZONE 'UTC')
    ) AS eff_return_at
  FROM public.bookings b
),
normalized AS (
  SELECT
    c.id,
    c.eff_pickup_at,
    CASE
      WHEN c.eff_return_at > c.eff_pickup_at THEN c.eff_return_at
      ELSE c.eff_pickup_at + interval '1 day'
    END AS safe_return_at,
    GREATEST(
      1,
      ceil(
        EXTRACT(
          EPOCH FROM (
            GREATEST(c.eff_return_at, c.eff_pickup_at + interval '1 second') - c.eff_pickup_at
          )
        ) / 86400.0
      )::integer
    ) AS calc_days
  FROM computed c
)
UPDATE public.bookings b
SET
  booking_code = COALESCE(NULLIF(trim(b.booking_code), ''), 'BK-' || upper(substr(b.id::text, 1, 8))),
  pickup_code = COALESCE(NULLIF(trim(b.pickup_code), ''), 'FP-' || upper(substr(b.id::text, 1, 4))),
  pickup_at = n.eff_pickup_at,
  return_at = n.safe_return_at,
  pickup_date = COALESCE(b.pickup_date, (n.eff_pickup_at AT TIME ZONE 'UTC')::date),
  return_date = COALESCE(b.return_date, (n.safe_return_at AT TIME ZONE 'UTC')::date),
  pickup_time = COALESCE(NULLIF(trim(b.pickup_time), ''), to_char(n.eff_pickup_at AT TIME ZONE 'UTC', 'HH24:MI'), '10:00'),
  return_time = COALESCE(NULLIF(trim(b.return_time), ''), to_char(n.safe_return_at AT TIME ZONE 'UTC', 'HH24:MI'), '10:00'),
  days = COALESCE(NULLIF(b.days, 0), n.calc_days),
  daily_rate = CASE
    WHEN b.daily_rate IS NOT NULL AND b.daily_rate > 0 THEN b.daily_rate
    WHEN b.total_amount IS NOT NULL AND b.total_amount > 0 THEN
      round((b.total_amount / GREATEST(1, COALESCE(NULLIF(b.days, 0), n.calc_days)))::numeric, 2)
    ELSE COALESCE(b.daily_rate, 0)
  END,
  total_amount = CASE
    WHEN b.total_amount IS NOT NULL THEN b.total_amount
    WHEN b.daily_rate IS NOT NULL THEN
      round((GREATEST(1, COALESCE(NULLIF(b.days, 0), n.calc_days)) * b.daily_rate)::numeric, 2)
    ELSE 0
  END,
  security_deposit_amount = COALESCE(b.security_deposit_amount, b.security_deposit, 250.00),
  security_deposit = COALESCE(b.security_deposit, b.security_deposit_amount, 250.00),
  pickup_hub = COALESCE(NULLIF(trim(b.pickup_hub), ''), NULLIF(trim(b.pickup_location), ''), 'Main Hub'),
  pickup_location = COALESCE(NULLIF(trim(b.pickup_location), ''), NULLIF(trim(b.pickup_hub), ''), 'Main Hub'),
  return_location = COALESCE(NULLIF(trim(b.return_location), ''), NULLIF(trim(b.pickup_location), ''), NULLIF(trim(b.pickup_hub), ''), 'Main Hub'),
  status = CASE lower(COALESCE(NULLIF(trim(b.status), ''), 'reserved'))
    WHEN 'reserved' THEN 'Reserved'
    WHEN 'active' THEN 'Active'
    WHEN 'completed' THEN 'Completed'
    WHEN 'cancelled' THEN 'Cancelled'
    ELSE b.status
  END,
  created_at = COALESCE(b.created_at, now()),
  updated_at = COALESCE(b.updated_at, b.created_at, now())
FROM normalized n
WHERE b.id = n.id
  AND (
    b.booking_code IS NULL OR trim(b.booking_code) = ''
    OR b.pickup_code IS NULL OR trim(b.pickup_code) = ''
    OR b.pickup_at IS NULL
    OR b.return_at IS NULL OR b.return_at <= b.pickup_at
    OR b.pickup_date IS NULL
    OR b.return_date IS NULL
    OR b.pickup_time IS NULL OR trim(b.pickup_time) = ''
    OR b.return_time IS NULL OR trim(b.return_time) = ''
    OR b.days IS NULL OR b.days <= 0
    OR b.daily_rate IS NULL
    OR b.total_amount IS NULL
    OR b.security_deposit IS NULL
    OR b.security_deposit_amount IS NULL
    OR b.pickup_hub IS NULL OR trim(b.pickup_hub) = ''
    OR b.pickup_location IS NULL OR trim(b.pickup_location) = ''
    OR b.return_location IS NULL OR trim(b.return_location) = ''
    OR b.status IS NULL OR b.status IN ('reserved', 'active', 'completed', 'cancelled')
    OR b.created_at IS NULL
    OR b.updated_at IS NULL
  );

-- Set defaults & NOT NULL constraints AFTER backfill
ALTER TABLE public.bookings ALTER COLUMN pickup_time SET DEFAULT '10:00';
ALTER TABLE public.bookings ALTER COLUMN return_time SET DEFAULT '10:00';
ALTER TABLE public.bookings ALTER COLUMN days SET DEFAULT 1;
ALTER TABLE public.bookings ALTER COLUMN days SET NOT NULL;
ALTER TABLE public.bookings ALTER COLUMN daily_rate SET DEFAULT 0;
ALTER TABLE public.bookings ALTER COLUMN daily_rate SET NOT NULL;
ALTER TABLE public.bookings ALTER COLUMN total_amount SET DEFAULT 0;
ALTER TABLE public.bookings ALTER COLUMN total_amount SET NOT NULL;
ALTER TABLE public.bookings ALTER COLUMN security_deposit SET DEFAULT 250.00;
ALTER TABLE public.bookings ALTER COLUMN security_deposit SET NOT NULL;
ALTER TABLE public.bookings ALTER COLUMN security_deposit_amount SET DEFAULT 250.00;
ALTER TABLE public.bookings ALTER COLUMN security_deposit_amount SET NOT NULL;
ALTER TABLE public.bookings ALTER COLUMN pickup_hub SET DEFAULT 'Main Hub';
ALTER TABLE public.bookings ALTER COLUMN pickup_hub SET NOT NULL;
ALTER TABLE public.bookings ALTER COLUMN status SET DEFAULT 'Reserved';
ALTER TABLE public.bookings ALTER COLUMN status SET NOT NULL;
ALTER TABLE public.bookings ALTER COLUMN created_at SET DEFAULT now();
ALTER TABLE public.bookings ALTER COLUMN created_at SET NOT NULL;
ALTER TABLE public.bookings ALTER COLUMN updated_at SET DEFAULT now();
ALTER TABLE public.bookings ALTER COLUMN updated_at SET NOT NULL;

ALTER TABLE public.bookings DROP CONSTRAINT IF EXISTS bookings_status_check;
ALTER TABLE public.bookings
  ADD CONSTRAINT bookings_status_check
  CHECK (status IN ('Reserved', 'Active', 'Completed', 'Cancelled'));

-- Verify/enforce unique constraint or non-partial single-key-column unique index
-- on `bookings(booking_code)` (ignores INCLUDE columns & partial/expression indexes).
DO $$
DECLARE
  v_dup_codes text;
  v_has_unique boolean;
BEGIN
  SELECT EXISTS (
    SELECT 1
    FROM pg_constraint c
    JOIN pg_attribute a
      ON a.attrelid = c.conrelid
     AND a.attnum = c.conkey[1]
    WHERE c.conrelid = 'public.bookings'::regclass
      AND c.contype IN ('u', 'p')
      AND array_length(c.conkey, 1) = 1
      AND a.attname = 'booking_code'
      AND NOT a.attisdropped
      AND NOT c.condeferrable
  ) OR EXISTS (
    SELECT 1
    FROM pg_index i
    JOIN pg_attribute a
      ON a.attrelid = i.indrelid
     AND a.attnum = i.indkey[0]
    WHERE i.indrelid = 'public.bookings'::regclass
      AND i.indisunique
      AND i.indisvalid
      AND i.indisready
      AND i.indimmediate
      AND i.indpred IS NULL
      AND i.indexprs IS NULL
      AND i.indnkeyatts = 1
      AND a.attname = 'booking_code'
      AND NOT a.attisdropped
  ) INTO v_has_unique;

  IF NOT v_has_unique THEN
    SELECT string_agg(booking_code || ' (' || cnt || 'x)', ', ')
    INTO v_dup_codes
    FROM (
      SELECT booking_code, count(*) AS cnt
      FROM public.bookings
      WHERE booking_code IS NOT NULL
      GROUP BY booking_code
      HAVING count(*) > 1
    ) d;

    IF v_dup_codes IS NOT NULL THEN
      RAISE EXCEPTION 'Migration halted: duplicate bookings.booking_code values prevent unique constraint: %', v_dup_codes;
    END IF;

    ALTER TABLE public.bookings ADD CONSTRAINT bookings_booking_code_unique UNIQUE (booking_code);
  END IF;
END $$;

ALTER TABLE public.bookings ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.bookings FROM anon;
-- Revoke direct UPDATE/DELETE from `authenticated` so customers CANNOT directly
-- patch booking status, pricing, dates, ownership, or inspections via PostgREST.
-- Customers create Reserved bookings via INSERT (RLS + BEFORE INSERT trigger) and
-- cancel/inspect via trusted `SECURITY DEFINER` RPCs; admins update via RPC.
REVOKE UPDATE, DELETE ON public.bookings FROM authenticated;
GRANT SELECT, INSERT ON public.bookings TO authenticated;

-- -----------------------------------------------------------------------------
-- 4. RECEIPTS TABLE (consistent non-forged defaults)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.receipts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  receipt_number text UNIQUE NOT NULL,
  booking_id uuid UNIQUE NOT NULL REFERENCES public.bookings(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  booking_code text,
  customer_name text,
  customer_email text,
  vehicle_name text,
  vehicle_plate text,
  pickup_date text,
  return_date text,
  pickup_location text,
  return_location text,
  rental_days integer NOT NULL DEFAULT 1,
  daily_rate numeric(10, 2) NOT NULL DEFAULT 0,
  base_rental_fee numeric(10, 2) NOT NULL DEFAULT 0,
  distance_driven_km integer NOT NULL DEFAULT 0,
  included_km integer NOT NULL DEFAULT 200,
  extra_mileage_fee numeric(10, 2) NOT NULL DEFAULT 0,
  fuel_difference_pct integer NOT NULL DEFAULT 0,
  refuel_fee numeric(10, 2) NOT NULL DEFAULT 0,
  damage_assessment_fee numeric(10, 2) NOT NULL DEFAULT 0,
  service_fee numeric(10, 2) NOT NULL DEFAULT 18.00,
  security_deposit_amount numeric(10, 2) NOT NULL DEFAULT 250.00,
  security_deposit_status text NOT NULL DEFAULT 'Pending Release',
  total_amount numeric(10, 2) NOT NULL DEFAULT 0,
  payment_status text NOT NULL DEFAULT 'Pending Settlement',
  review_status text NOT NULL DEFAULT 'Pending Review',
  issued_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS receipt_number text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS booking_id uuid REFERENCES public.bookings(id) ON DELETE CASCADE;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS user_id uuid REFERENCES auth.users(id) ON DELETE CASCADE;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS booking_code text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS customer_name text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS customer_email text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS vehicle_name text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS vehicle_plate text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS pickup_date text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS return_date text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS pickup_location text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS return_location text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS rental_days integer;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS daily_rate numeric(10, 2);
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS base_rental_fee numeric(10, 2);
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS distance_driven_km integer;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS included_km integer;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS extra_mileage_fee numeric(10, 2);
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS fuel_difference_pct integer;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS refuel_fee numeric(10, 2);
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS damage_assessment_fee numeric(10, 2);
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS service_fee numeric(10, 2);
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS security_deposit_amount numeric(10, 2);
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS security_deposit_status text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS total_amount numeric(10, 2);
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS payment_status text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS review_status text;
ALTER TABLE public.receipts ADD COLUMN IF NOT EXISTS issued_at timestamptz;

-- Backfill NULLs on receipts cleanly without clobbering existing values
UPDATE public.receipts
SET
  rental_days = COALESCE(rental_days, 1),
  daily_rate = COALESCE(daily_rate, 0),
  base_rental_fee = COALESCE(base_rental_fee, 0),
  distance_driven_km = COALESCE(distance_driven_km, 0),
  included_km = COALESCE(included_km, 200),
  extra_mileage_fee = COALESCE(extra_mileage_fee, 0),
  fuel_difference_pct = COALESCE(fuel_difference_pct, 0),
  refuel_fee = COALESCE(refuel_fee, 0),
  damage_assessment_fee = COALESCE(damage_assessment_fee, 0),
  service_fee = COALESCE(service_fee, 18.00),
  security_deposit_amount = COALESCE(security_deposit_amount, 250.00),
  security_deposit_status = COALESCE(NULLIF(trim(security_deposit_status), ''), 'Pending Release'),
  total_amount = COALESCE(total_amount, 0),
  payment_status = COALESCE(NULLIF(trim(payment_status), ''), 'Pending Settlement'),
  review_status = COALESCE(NULLIF(trim(review_status), ''), 'Pending Review'),
  issued_at = COALESCE(issued_at, now())
WHERE
  rental_days IS NULL
  OR daily_rate IS NULL
  OR base_rental_fee IS NULL
  OR security_deposit_status IS NULL
  OR payment_status IS NULL
  OR review_status IS NULL
  OR issued_at IS NULL;

-- Make defaults consistent across existing and fresh `receipts` tables
ALTER TABLE public.receipts ALTER COLUMN rental_days SET DEFAULT 1;
ALTER TABLE public.receipts ALTER COLUMN rental_days SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN daily_rate SET DEFAULT 0;
ALTER TABLE public.receipts ALTER COLUMN daily_rate SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN base_rental_fee SET DEFAULT 0;
ALTER TABLE public.receipts ALTER COLUMN base_rental_fee SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN distance_driven_km SET DEFAULT 0;
ALTER TABLE public.receipts ALTER COLUMN distance_driven_km SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN included_km SET DEFAULT 200;
ALTER TABLE public.receipts ALTER COLUMN included_km SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN extra_mileage_fee SET DEFAULT 0;
ALTER TABLE public.receipts ALTER COLUMN extra_mileage_fee SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN fuel_difference_pct SET DEFAULT 0;
ALTER TABLE public.receipts ALTER COLUMN fuel_difference_pct SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN refuel_fee SET DEFAULT 0;
ALTER TABLE public.receipts ALTER COLUMN refuel_fee SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN damage_assessment_fee SET DEFAULT 0;
ALTER TABLE public.receipts ALTER COLUMN damage_assessment_fee SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN service_fee SET DEFAULT 18.00;
ALTER TABLE public.receipts ALTER COLUMN service_fee SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN security_deposit_amount SET DEFAULT 250.00;
ALTER TABLE public.receipts ALTER COLUMN security_deposit_amount SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN security_deposit_status SET DEFAULT 'Pending Release';
ALTER TABLE public.receipts ALTER COLUMN security_deposit_status SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN total_amount SET DEFAULT 0;
ALTER TABLE public.receipts ALTER COLUMN total_amount SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN payment_status SET DEFAULT 'Pending Settlement';
ALTER TABLE public.receipts ALTER COLUMN payment_status SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN review_status SET DEFAULT 'Pending Review';
ALTER TABLE public.receipts ALTER COLUMN review_status SET NOT NULL;
ALTER TABLE public.receipts ALTER COLUMN issued_at SET DEFAULT now();
ALTER TABLE public.receipts ALTER COLUMN issued_at SET NOT NULL;

-- Verify/enforce unique constraints or non-partial single-key-column unique indexes
-- on `receipts(receipt_number)` and `receipts(booking_id)`.
DO $$
DECLARE
  v_dup_numbers text;
  v_dup_bookings text;
  v_has_num_unique boolean;
  v_has_bk_unique boolean;
BEGIN
  SELECT EXISTS (
    SELECT 1
    FROM pg_constraint c
    JOIN pg_attribute a
      ON a.attrelid = c.conrelid
     AND a.attnum = c.conkey[1]
    WHERE c.conrelid = 'public.receipts'::regclass
      AND c.contype IN ('u', 'p')
      AND array_length(c.conkey, 1) = 1
      AND a.attname = 'receipt_number'
      AND NOT a.attisdropped
      AND NOT c.condeferrable
  ) OR EXISTS (
    SELECT 1
    FROM pg_index i
    JOIN pg_attribute a
      ON a.attrelid = i.indrelid
     AND a.attnum = i.indkey[0]
    WHERE i.indrelid = 'public.receipts'::regclass
      AND i.indisunique
      AND i.indisvalid
      AND i.indisready
      AND i.indimmediate
      AND i.indpred IS NULL
      AND i.indexprs IS NULL
      AND i.indnkeyatts = 1
      AND a.attname = 'receipt_number'
      AND NOT a.attisdropped
  ) INTO v_has_num_unique;

  IF NOT v_has_num_unique THEN
    SELECT string_agg(receipt_number || ' (' || cnt || 'x)', ', ')
    INTO v_dup_numbers
    FROM (
      SELECT receipt_number, count(*) AS cnt
      FROM public.receipts
      WHERE receipt_number IS NOT NULL
      GROUP BY receipt_number
      HAVING count(*) > 1
    ) d;

    IF v_dup_numbers IS NOT NULL THEN
      RAISE EXCEPTION 'Migration halted: duplicate receipts.receipt_number values prevent unique constraint: %', v_dup_numbers;
    END IF;

    ALTER TABLE public.receipts ADD CONSTRAINT receipts_receipt_number_unique UNIQUE (receipt_number);
  END IF;

  SELECT EXISTS (
    SELECT 1
    FROM pg_constraint c
    JOIN pg_attribute a
      ON a.attrelid = c.conrelid
     AND a.attnum = c.conkey[1]
    WHERE c.conrelid = 'public.receipts'::regclass
      AND c.contype IN ('u', 'p')
      AND array_length(c.conkey, 1) = 1
      AND a.attname = 'booking_id'
      AND NOT a.attisdropped
      AND NOT c.condeferrable
  ) OR EXISTS (
    SELECT 1
    FROM pg_index i
    JOIN pg_attribute a
      ON a.attrelid = i.indrelid
     AND a.attnum = i.indkey[0]
    WHERE i.indrelid = 'public.receipts'::regclass
      AND i.indisunique
      AND i.indisvalid
      AND i.indisready
      AND i.indimmediate
      AND i.indpred IS NULL
      AND i.indexprs IS NULL
      AND i.indnkeyatts = 1
      AND a.attname = 'booking_id'
      AND NOT a.attisdropped
  ) INTO v_has_bk_unique;

  IF NOT v_has_bk_unique THEN
    SELECT string_agg(booking_id::text || ' (' || cnt || 'x)', ', ')
    INTO v_dup_bookings
    FROM (
      SELECT booking_id, count(*) AS cnt
      FROM public.receipts
      WHERE booking_id IS NOT NULL
      GROUP BY booking_id
      HAVING count(*) > 1
    ) d;

    IF v_dup_bookings IS NOT NULL THEN
      RAISE EXCEPTION 'Migration halted: duplicate receipts.booking_id values prevent unique constraint: %', v_dup_bookings;
    END IF;

    ALTER TABLE public.receipts ADD CONSTRAINT receipts_booking_id_unique UNIQUE (booking_id);
  END IF;
END $$;

ALTER TABLE public.receipts ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.receipts FROM anon;
-- Customers and direct table writers must NOT INSERT/UPDATE/DELETE `receipts` directly;
-- receipt creation goes through `generate_booking_receipt(uuid)` and admin review
-- goes through `review_booking_receipt(...)`.
REVOKE INSERT, UPDATE, DELETE ON public.receipts FROM authenticated;
GRANT SELECT ON public.receipts TO authenticated;

-- -----------------------------------------------------------------------------
-- 5. INDEXES FOR AVAILABILITY, LOOKUPS & MULTI-INSTANCE OVERLAP PROTECTION
-- -----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_vehicles_status ON public.vehicles(status);
CREATE INDEX IF NOT EXISTS idx_vehicles_is_available ON public.vehicles(is_available);
CREATE INDEX IF NOT EXISTS idx_vehicles_registration_number ON public.vehicles(registration_number);
CREATE INDEX IF NOT EXISTS idx_bookings_user_id ON public.bookings(user_id);
CREATE INDEX IF NOT EXISTS idx_bookings_vehicle_dates ON public.bookings(vehicle_id, pickup_date, return_date);
CREATE INDEX IF NOT EXISTS idx_bookings_vehicle_timestamps ON public.bookings(vehicle_id, pickup_at, return_at);
CREATE INDEX IF NOT EXISTS idx_receipts_booking_id ON public.receipts(booking_id);
CREATE INDEX IF NOT EXISTS idx_receipts_user_id ON public.receipts(user_id);

CREATE EXTENSION IF NOT EXISTS btree_gist;

DO $$
DECLARE
  v_has_valid_overlap boolean := false;
  v_named_wrong_exists boolean := false;
  v_invalid_ranges text;
  v_overlap_conflicts text;
  v_rec record;
  v_def text;
  v_pred text;
  v_pred_literals text[];
BEGIN
  -- Inspect every exclusion constraint on `public.bookings` carefully.
  -- Do NOT accept an unrelated exclusion constraint, and verify the exact
  -- `vehicle_id WITH =`, `tstzrange(pickup_at, return_at, '[)') WITH &&`,
  -- and `WHERE (status IN ('Reserved', 'Active'))` definition.
  FOR v_rec IN
    SELECT
      c.conname,
      pg_get_constraintdef(c.oid) AS condef,
      pg_get_expr(i.indpred, i.indrelid) AS pred,
      am.amname,
      i.indnkeyatts,
      i.indkey,
      i.indisvalid,
      i.indisready,
      a.attname AS key0_name
    FROM pg_constraint c
    JOIN pg_index i ON i.indexrelid = c.conindid
    JOIN pg_class ic ON ic.oid = i.indexrelid
    JOIN pg_am am ON am.oid = ic.relam
    LEFT JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = i.indkey[0]
    WHERE c.conrelid = 'public.bookings'::regclass
      AND c.contype = 'x'
  LOOP
    v_def := COALESCE(v_rec.condef, '');
    v_pred := COALESCE(v_rec.pred, '');

    SELECT COALESCE(array_agg(m[1] ORDER BY m[1]), ARRAY[]::text[])
    INTO v_pred_literals
    FROM regexp_matches(v_pred, '''([^'']+)''', 'g') AS m;

    IF v_rec.amname = 'gist'
       AND v_rec.indisvalid
       AND v_rec.indisready
       AND v_rec.indnkeyatts = 2
       AND v_rec.key0_name = 'vehicle_id'
       AND v_rec.indkey[1] = 0
       AND v_def ~* 'vehicle_id\s+WITH\s+='
       AND v_def ~* 'tstzrange\s*\(\s*pickup_at\s*,\s*return_at(?:\s*,\s*''\[\)''(?:::text)?)?\s*\)\s+WITH\s+&&'
       AND v_pred ~* '\mstatus\M'
       AND v_pred !~* '(<>|!=|\mNOT\M)'
       AND v_pred_literals = ARRAY['Active', 'Reserved'] THEN
      v_has_valid_overlap := true;
    ELSIF v_rec.conname = 'bookings_no_overlap' THEN
      v_named_wrong_exists := true;
    END IF;
  END LOOP;

  IF NOT v_has_valid_overlap THEN
    SELECT string_agg(id::text, ', ')
    INTO v_invalid_ranges
    FROM public.bookings
    WHERE status IN ('Reserved', 'Active')
      AND (pickup_at IS NULL OR return_at IS NULL OR return_at <= pickup_at);

    IF v_invalid_ranges IS NOT NULL THEN
      RAISE EXCEPTION 'Migration halted: Reserved/Active bookings have missing or inverted timestamps preventing bookings_no_overlap: %', v_invalid_ranges;
    END IF;

    SELECT string_agg(a.id::text || ' <-> ' || b.id::text, ', ')
    INTO v_overlap_conflicts
    FROM public.bookings a
    JOIN public.bookings b
      ON a.id < b.id
     AND a.vehicle_id = b.vehicle_id
     AND a.status IN ('Reserved', 'Active')
     AND b.status IN ('Reserved', 'Active')
     AND tstzrange(a.pickup_at, a.return_at, '[)')
         && tstzrange(b.pickup_at, b.return_at, '[)');

    IF v_overlap_conflicts IS NOT NULL THEN
      RAISE EXCEPTION 'Migration halted: overlapping Reserved/Active bookings prevent bookings_no_overlap constraint: %', v_overlap_conflicts;
    END IF;

    IF v_named_wrong_exists THEN
      ALTER TABLE public.bookings DROP CONSTRAINT bookings_no_overlap;
    END IF;

    IF NOT EXISTS (
      SELECT 1 FROM pg_constraint
      WHERE conrelid = 'public.bookings'::regclass
        AND conname = 'bookings_no_overlap'
    ) THEN
      ALTER TABLE public.bookings
        ADD CONSTRAINT bookings_no_overlap
        EXCLUDE USING gist (
          vehicle_id WITH =,
          tstzrange(pickup_at, return_at, '[)') WITH &&
        )
        WHERE (status IN ('Reserved', 'Active'));
    ELSE
      RAISE EXCEPTION 'Migration halted: existing constraint bookings_no_overlap could not be verified or replaced safely.';
    END IF;
  END IF;
END $$;

-- -----------------------------------------------------------------------------
-- 6. HARDENED ROLE HELPERS, IMMUTABILITY TRIGGERS & TRUSTED RPCs
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.current_profile_role()
RETURNS text
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  SELECT COALESCE(
    (SELECT role FROM public.profiles WHERE id = auth.uid() LIMIT 1),
    'customer'
  );
$$;

REVOKE ALL ON FUNCTION public.current_profile_role() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.current_profile_role() TO authenticated;

CREATE OR REPLACE FUNCTION public.is_admin()
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  SELECT COALESCE(
    (SELECT role = 'admin' FROM public.profiles WHERE id = auth.uid() LIMIT 1),
    false
  );
$$;

REVOKE ALL ON FUNCTION public.is_admin() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_admin() TO authenticated;

-- Prevent authenticated non-admins from inserting an admin profile or updating role.
CREATE OR REPLACE FUNCTION public.protect_profile_role()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
  IF auth.uid() IS NOT NULL AND NOT public.is_admin() THEN
    IF TG_OP = 'INSERT' THEN
      IF NEW.role IS DISTINCT FROM 'customer' THEN
        RAISE EXCEPTION 'Only administrators can assign non-customer roles';
      END IF;
    ELSIF TG_OP = 'UPDATE' THEN
      IF NEW.role IS DISTINCT FROM OLD.role THEN
        RAISE EXCEPTION 'Customers cannot modify their own role';
      END IF;
    END IF;
  END IF;
  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_protect_profile_role ON public.profiles;
CREATE TRIGGER trg_protect_profile_role
  BEFORE INSERT OR UPDATE ON public.profiles
  FOR EACH ROW
  EXECUTE FUNCTION public.protect_profile_role();

-- Booking pricing, ownership, availability, and inspection immutability guard.
-- On customer INSERT, derives authoritative daily_rate/days/total_amount/deposit
-- from `public.vehicles` so manipulated client totals cannot persist.
-- On direct UPDATE, rejects non-admin modifications outside trusted RPCs.
CREATE OR REPLACE FUNCTION public.protect_booking_financials()
RETURNS trigger
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_vehicle public.vehicles%ROWTYPE;
  v_vehicle_status text;
  v_trusted_op boolean;
  v_rate numeric(10, 2);
BEGIN
  v_trusted_op := current_setting('app.trusted_booking_op', true) = 'true';

  -- Synchronize pickup_at/return_at and pickup_date/return_date
  NEW.pickup_time := COALESCE(NULLIF(trim(NEW.pickup_time), ''), to_char(NEW.pickup_at AT TIME ZONE 'UTC', 'HH24:MI'), '10:00');
  NEW.return_time := COALESCE(NULLIF(trim(NEW.return_time), ''), to_char(NEW.return_at AT TIME ZONE 'UTC', 'HH24:MI'), '10:00');
  NEW.pickup_at := COALESCE(
    NEW.pickup_at,
    ((NEW.pickup_date::text || ' ' || NEW.pickup_time)::timestamp AT TIME ZONE 'UTC')
  );
  NEW.return_at := COALESCE(
    NEW.return_at,
    ((NEW.return_date::text || ' ' || NEW.return_time)::timestamp AT TIME ZONE 'UTC')
  );
  NEW.pickup_date := COALESCE(NEW.pickup_date, (NEW.pickup_at AT TIME ZONE 'UTC')::date);
  NEW.return_date := COALESCE(NEW.return_date, (NEW.return_at AT TIME ZONE 'UTC')::date);

  IF NEW.pickup_at IS NULL OR NEW.return_at IS NULL OR NEW.return_at <= NEW.pickup_at THEN
    RAISE EXCEPTION 'Return date and time must be after pickup date and time';
  END IF;

  IF TG_OP = 'INSERT' THEN
    NEW.id := COALESCE(NEW.id, gen_random_uuid());
    NEW.booking_code := COALESCE(NULLIF(trim(NEW.booking_code), ''), 'BK-' || upper(substr(NEW.id::text, 1, 8)));
    NEW.pickup_code := COALESCE(NULLIF(trim(NEW.pickup_code), ''), 'FP-' || upper(substr(NEW.id::text, 1, 4)));
  END IF;

  IF TG_OP = 'INSERT' AND auth.uid() IS NOT NULL AND NOT public.is_admin() AND NOT v_trusted_op THEN
    IF NEW.user_id IS DISTINCT FROM auth.uid() THEN
      RAISE EXCEPTION 'Customers can only create bookings for themselves';
    END IF;

    SELECT * INTO v_vehicle FROM public.vehicles WHERE id = NEW.vehicle_id LIMIT 1;
    IF NOT FOUND THEN
      RAISE EXCEPTION 'Vehicle not found';
    END IF;

    v_vehicle_status := COALESCE(
      NULLIF(trim(v_vehicle.status), ''),
      CASE WHEN v_vehicle.is_available IS FALSE THEN 'Unavailable' ELSE 'Available' END
    );
    IF v_vehicle_status IN ('Maintenance', 'Unavailable') THEN
      RAISE EXCEPTION 'Vehicle is unavailable for booking (%)' , v_vehicle_status;
    END IF;

    v_rate := COALESCE(v_vehicle.daily_rate, v_vehicle.price_per_day, 0);
    NEW.days := GREATEST(1, ceil(EXTRACT(EPOCH FROM (NEW.return_at - NEW.pickup_at)) / 86400.0)::integer);
    NEW.daily_rate := v_rate;
    NEW.total_amount := round((NEW.days * v_rate)::numeric, 2);
    NEW.security_deposit := 250.00;
    NEW.security_deposit_amount := 250.00;
    NEW.status := 'Reserved';
    NEW.pickup_inspection := NULL;
    NEW.return_inspection := NULL;
    NEW.pickup_hub := COALESCE(NULLIF(trim(NEW.pickup_hub), ''), NULLIF(trim(NEW.pickup_location), ''), v_vehicle.hub, 'Main Hub');
    NEW.pickup_location := COALESCE(NULLIF(trim(NEW.pickup_location), ''), NEW.pickup_hub);
    NEW.return_location := COALESCE(NULLIF(trim(NEW.return_location), ''), NEW.pickup_location);
  ELSIF TG_OP = 'UPDATE' AND auth.uid() IS NOT NULL AND NOT public.is_admin() AND NOT v_trusted_op THEN
    RAISE EXCEPTION 'Direct booking updates are not allowed for customer accounts';
  END IF;

  NEW.updated_at := now();
  RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_protect_booking_financials ON public.bookings;
CREATE TRIGGER trg_protect_booking_financials
  BEFORE INSERT OR UPDATE ON public.bookings
  FOR EACH ROW
  EXECUTE FUNCTION public.protect_booking_financials();

-- Trusted RPC: Cancel own Reserved booking (customer or admin)
CREATE OR REPLACE FUNCTION public.cancel_own_booking(p_booking_id uuid)
RETURNS public.bookings
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_booking public.bookings%ROWTYPE;
  v_updated public.bookings%ROWTYPE;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Authentication required';
  END IF;

  SELECT * INTO v_booking FROM public.bookings WHERE id = p_booking_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Booking not found';
  END IF;

  IF v_booking.user_id <> auth.uid() AND NOT public.is_admin() THEN
    RAISE EXCEPTION 'Not authorized to cancel this booking';
  END IF;

  IF v_booking.status <> 'Reserved' THEN
    RAISE EXCEPTION 'Only Reserved bookings can be cancelled (current: %)', v_booking.status;
  END IF;

  PERFORM set_config('app.trusted_booking_op', 'true', true);
  UPDATE public.bookings
  SET status = 'Cancelled', updated_at = now()
  WHERE id = v_booking.id
  RETURNING * INTO v_updated;
  PERFORM set_config('app.trusted_booking_op', 'false', true);

  RETURN v_updated;
END;
$$;

REVOKE ALL ON FUNCTION public.cancel_own_booking(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.cancel_own_booking(uuid) TO authenticated;

-- Trusted RPC: Submit 4-side pickup inspection & transition Reserved -> Active
CREATE OR REPLACE FUNCTION public.submit_pickup_inspection(
  p_booking_id uuid,
  p_inspection jsonb
)
RETURNS public.bookings
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_booking public.bookings%ROWTYPE;
  v_updated public.bookings%ROWTYPE;
  v_odo integer;
  v_fuel integer;
  v_photos jsonb;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Authentication required';
  END IF;

  SELECT * INTO v_booking FROM public.bookings WHERE id = p_booking_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Booking not found';
  END IF;

  IF v_booking.user_id <> auth.uid() AND NOT public.is_admin() THEN
    RAISE EXCEPTION 'Not authorized to inspect this booking';
  END IF;

  IF v_booking.status <> 'Reserved' THEN
    RAISE EXCEPTION 'Pickup inspection requires Reserved status (current: %)', v_booking.status;
  END IF;

  v_photos := COALESCE(p_inspection->'photos', '{}'::jsonb);
  IF NOT (v_photos ? 'front' AND v_photos ? 'rear' AND v_photos ? 'left' AND v_photos ? 'right') THEN
    RAISE EXCEPTION 'All 4 side photos (front, rear, left, right) are required';
  END IF;

  v_odo := COALESCE((p_inspection->>'odometer_km')::integer, -1);
  v_fuel := COALESCE((p_inspection->>'fuel_level')::integer, -1);
  IF v_odo < 0 OR v_fuel < 0 OR v_fuel > 100 THEN
    RAISE EXCEPTION 'Valid pickup odometer_km and fuel_level (0-100) are required';
  END IF;

  PERFORM set_config('app.trusted_booking_op', 'true', true);
  UPDATE public.bookings
  SET
    status = 'Active',
    pickup_inspection = p_inspection,
    updated_at = now()
  WHERE id = v_booking.id
  RETURNING * INTO v_updated;
  PERFORM set_config('app.trusted_booking_op', 'false', true);

  UPDATE public.vehicles
  SET
    status = 'Active',
    is_available = false,
    odometer_km = v_odo,
    fuel_level = v_fuel,
    updated_at = now()
  WHERE id = v_booking.vehicle_id;

  RETURN v_updated;
END;
$$;

REVOKE ALL ON FUNCTION public.submit_pickup_inspection(uuid, jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.submit_pickup_inspection(uuid, jsonb) TO authenticated;

-- Trusted RPC: Submit 4-side return inspection & transition Active -> Completed
CREATE OR REPLACE FUNCTION public.submit_return_inspection(
  p_booking_id uuid,
  p_inspection jsonb
)
RETURNS public.bookings
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_booking public.bookings%ROWTYPE;
  v_updated public.bookings%ROWTYPE;
  v_pickup_odo integer;
  v_odo integer;
  v_fuel integer;
  v_damage boolean;
  v_photos jsonb;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Authentication required';
  END IF;

  SELECT * INTO v_booking FROM public.bookings WHERE id = p_booking_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Booking not found';
  END IF;

  IF v_booking.user_id <> auth.uid() AND NOT public.is_admin() THEN
    RAISE EXCEPTION 'Not authorized to inspect this booking';
  END IF;

  IF v_booking.status <> 'Active' THEN
    RAISE EXCEPTION 'Return inspection requires Active status (current: %)', v_booking.status;
  END IF;

  v_photos := COALESCE(p_inspection->'photos', '{}'::jsonb);
  IF NOT (v_photos ? 'front' AND v_photos ? 'rear' AND v_photos ? 'left' AND v_photos ? 'right') THEN
    RAISE EXCEPTION 'All 4 side photos (front, rear, left, right) are required';
  END IF;

  v_pickup_odo := COALESCE((v_booking.pickup_inspection->>'odometer_km')::integer, 0);
  v_odo := COALESCE((p_inspection->>'odometer_km')::integer, -1);
  v_fuel := COALESCE((p_inspection->>'fuel_level')::integer, -1);
  v_damage := COALESCE((p_inspection->>'damage_reported')::boolean, false);

  IF v_odo < v_pickup_odo THEN
    RAISE EXCEPTION 'Return odometer (%) cannot be below pickup baseline (%)', v_odo, v_pickup_odo;
  END IF;
  IF v_fuel < 0 OR v_fuel > 100 THEN
    RAISE EXCEPTION 'Valid return fuel_level (0-100) is required';
  END IF;

  PERFORM set_config('app.trusted_booking_op', 'true', true);
  UPDATE public.bookings
  SET
    status = 'Completed',
    return_inspection = p_inspection,
    updated_at = now()
  WHERE id = v_booking.id
  RETURNING * INTO v_updated;
  PERFORM set_config('app.trusted_booking_op', 'false', true);

  UPDATE public.vehicles
  SET
    status = CASE WHEN v_damage THEN 'Maintenance' ELSE 'Available' END,
    is_available = NOT v_damage,
    odometer_km = v_odo,
    fuel_level = v_fuel,
    updated_at = now()
  WHERE id = v_booking.vehicle_id;

  RETURN v_updated;
END;
$$;

REVOKE ALL ON FUNCTION public.submit_return_inspection(uuid, jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.submit_return_inspection(uuid, jsonb) TO authenticated;

-- Trusted RPC: Admin-only booking status override
CREATE OR REPLACE FUNCTION public.admin_update_booking_status(
  p_booking_id uuid,
  p_status text
)
RETURNS public.bookings
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_updated public.bookings%ROWTYPE;
BEGIN
  IF auth.uid() IS NULL OR NOT public.is_admin() THEN
    RAISE EXCEPTION 'Administrator role required';
  END IF;

  IF p_status NOT IN ('Reserved', 'Active', 'Completed', 'Cancelled') THEN
    RAISE EXCEPTION 'Invalid booking status: %', p_status;
  END IF;

  PERFORM set_config('app.trusted_booking_op', 'true', true);
  UPDATE public.bookings
  SET status = p_status, updated_at = now()
  WHERE id = p_booking_id
  RETURNING * INTO v_updated;
  PERFORM set_config('app.trusted_booking_op', 'false', true);

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Booking not found';
  END IF;

  RETURN v_updated;
END;
$$;

REVOKE ALL ON FUNCTION public.admin_update_booking_status(uuid, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.admin_update_booking_status(uuid, text) TO authenticated;

-- Server-trusted receipt generator RPC.
-- Security rule: NEVER mark security_deposit_status='Released',
-- payment_status='Paid', or review_status='Approved' upon generation.
CREATE OR REPLACE FUNCTION public.generate_booking_receipt(p_booking_id uuid)
RETURNS public.receipts
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_booking public.bookings%ROWTYPE;
  v_vehicle public.vehicles%ROWTYPE;
  v_existing public.receipts%ROWTYPE;
  v_created public.receipts%ROWTYPE;
  v_pickup_odo integer;
  v_pickup_fuel integer;
  v_ret_odo integer;
  v_ret_fuel integer;
  v_damage_reported boolean;
  v_distance integer;
  v_included integer;
  v_extra_km integer;
  v_extra_fee numeric(10, 2);
  v_fuel_diff integer;
  v_refuel_fee numeric(10, 2);
  v_base_fee numeric(10, 2);
  v_service_fee numeric(10, 2) := 18.00;
  v_total numeric(10, 2);
  v_deposit_status text;
  v_review_status text;
BEGIN
  IF auth.uid() IS NULL THEN
    RAISE EXCEPTION 'Authentication required';
  END IF;

  SELECT * INTO v_booking
  FROM public.bookings
  WHERE id = p_booking_id
  LIMIT 1;

  IF NOT FOUND THEN
    RAISE EXCEPTION 'Booking not found';
  END IF;

  IF v_booking.user_id <> auth.uid() AND NOT public.is_admin() THEN
    RAISE EXCEPTION 'Not authorized to generate receipt for this booking';
  END IF;

  SELECT * INTO v_existing
  FROM public.receipts
  WHERE booking_id = v_booking.id
  LIMIT 1;
  IF FOUND THEN
    RETURN v_existing;
  END IF;

  IF v_booking.status <> 'Completed' OR v_booking.return_inspection IS NULL THEN
    RAISE EXCEPTION 'Return inspection must be completed before generating a receipt';
  END IF;

  SELECT * INTO v_vehicle FROM public.vehicles WHERE id = v_booking.vehicle_id LIMIT 1;

  v_pickup_odo := COALESCE((v_booking.pickup_inspection->>'odometer_km')::integer, 0);
  v_pickup_fuel := COALESCE((v_booking.pickup_inspection->>'fuel_level')::integer, 100);
  v_ret_odo := COALESCE((v_booking.return_inspection->>'odometer_km')::integer, v_pickup_odo);
  v_ret_fuel := COALESCE((v_booking.return_inspection->>'fuel_level')::integer, v_pickup_fuel);
  v_damage_reported := COALESCE((v_booking.return_inspection->>'damage_reported')::boolean, false);

  v_distance := GREATEST(0, v_ret_odo - v_pickup_odo);
  v_included := GREATEST(1, v_booking.days) * 200;
  v_extra_km := GREATEST(0, v_distance - v_included);
  v_extra_fee := round((v_extra_km * 0.45)::numeric, 2);

  v_fuel_diff := GREATEST(0, v_pickup_fuel - v_ret_fuel);
  v_refuel_fee := CASE WHEN v_fuel_diff > 5 THEN round((v_fuel_diff * 1.80)::numeric, 2) ELSE 0.00 END;
  v_base_fee := round((GREATEST(1, v_booking.days) * v_booking.daily_rate)::numeric, 2);
  v_total := round((v_base_fee + v_extra_fee + v_refuel_fee + v_service_fee)::numeric, 2);

  v_deposit_status := CASE WHEN v_damage_reported THEN 'Hold Pending Review' ELSE 'Pending Release' END;
  v_review_status := CASE WHEN v_damage_reported THEN 'Flagged' ELSE 'Pending Review' END;

  INSERT INTO public.receipts (
    receipt_number, booking_id, booking_code, user_id,
    customer_name, customer_email, vehicle_name, vehicle_plate,
    pickup_date, return_date, pickup_location, return_location,
    rental_days, daily_rate, base_rental_fee,
    distance_driven_km, included_km, extra_mileage_fee,
    fuel_difference_pct, refuel_fee, damage_assessment_fee,
    service_fee, security_deposit_amount, security_deposit_status,
    total_amount, payment_status, review_status, issued_at
  )
  VALUES (
    'RCP-' || replace(COALESCE(NULLIF(trim(v_booking.booking_code), ''), 'BK-' || upper(substr(v_booking.id::text, 1, 8))), 'BK-', ''),
    v_booking.id, v_booking.booking_code, v_booking.user_id,
    v_booking.customer_name, v_booking.customer_email, v_vehicle.name, COALESCE(v_vehicle.plate, v_vehicle.registration_number),
    v_booking.pickup_date::text, v_booking.return_date::text, v_booking.pickup_location, v_booking.return_location,
    v_booking.days, v_booking.daily_rate, v_base_fee,
    v_distance, v_included, v_extra_fee,
    v_fuel_diff, v_refuel_fee, 0.00,
    v_service_fee, v_booking.security_deposit_amount, v_deposit_status,
    v_total, 'Pending Settlement', v_review_status, now()
  )
  RETURNING * INTO v_created;

  RETURN v_created;
END;
$$;

REVOKE ALL ON FUNCTION public.generate_booking_receipt(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.generate_booking_receipt(uuid) TO authenticated;

-- Admin-only RPC: Authorize damage charges and confirm security deposit release/retention
CREATE OR REPLACE FUNCTION public.review_booking_receipt(
  p_receipt_id uuid,
  p_review_status text,
  p_security_deposit_status text DEFAULT NULL,
  p_damage_charge numeric DEFAULT NULL
)
RETURNS public.receipts
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
  v_current public.receipts%ROWTYPE;
  v_updated public.receipts%ROWTYPE;
  v_damage_fee numeric(10, 2);
  v_deposit_status text;
  v_total numeric(10, 2);
BEGIN
  IF auth.uid() IS NULL OR NOT public.is_admin() THEN
    RAISE EXCEPTION 'Administrator role required';
  END IF;

  IF p_review_status NOT IN ('Pending Review', 'Approved', 'Flagged', 'Resolved') THEN
    RAISE EXCEPTION 'Invalid review_status: %', p_review_status;
  END IF;

  SELECT * INTO v_current FROM public.receipts WHERE id = p_receipt_id FOR UPDATE;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Receipt not found';
  END IF;

  v_damage_fee := round(COALESCE(p_damage_charge, v_current.damage_assessment_fee, 0)::numeric, 2);
  IF v_damage_fee < 0 THEN
    RAISE EXCEPTION 'Damage charge cannot be negative';
  END IF;

  v_total := round((
    v_current.base_rental_fee
    + v_current.extra_mileage_fee
    + v_current.refuel_fee
    + v_damage_fee
    + v_current.service_fee
  )::numeric, 2);

  IF p_security_deposit_status IS NOT NULL THEN
    IF p_security_deposit_status NOT IN ('Pending Release', 'Released', 'Hold Pending Review', 'Partially Retained') THEN
      RAISE EXCEPTION 'Invalid security_deposit_status: %', p_security_deposit_status;
    END IF;
    v_deposit_status := p_security_deposit_status;
  ELSIF v_damage_fee > 0 THEN
    v_deposit_status := 'Partially Retained';
  ELSIF p_review_status IN ('Approved', 'Resolved') THEN
    v_deposit_status := 'Released';
  ELSE
    v_deposit_status := 'Hold Pending Review';
  END IF;

  UPDATE public.receipts
  SET
    review_status = p_review_status,
    security_deposit_status = v_deposit_status,
    damage_assessment_fee = v_damage_fee,
    total_amount = v_total
  WHERE id = v_current.id
  RETURNING * INTO v_updated;

  RETURN v_updated;
END;
$$;

REVOKE ALL ON FUNCTION public.review_booking_receipt(uuid, text, text, numeric) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.review_booking_receipt(uuid, text, text, numeric) TO authenticated;

-- -----------------------------------------------------------------------------
-- 7. NON-DESTRUCTIVE RLS POLICY CLEANUP & HARDENED POLICIES
--    - Removes legacy/conflicting permissive policies across profiles,
--      bookings, receipts, and vehicle write operations.
--    - Preserves any pre-existing public SELECT policy on `public.vehicles`.
-- -----------------------------------------------------------------------------
DO $$
DECLARE
  v_pol record;
BEGIN
  -- PROFILES: clean out all existing policies before recreating strict role-locked set
  FOR v_pol IN
    SELECT policyname FROM pg_policies
    WHERE schemaname = 'public' AND tablename = 'profiles'
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.profiles', v_pol.policyname);
  END LOOP;

  CREATE POLICY profiles_select_own_or_admin ON public.profiles
    FOR SELECT TO authenticated
    USING (id = auth.uid() OR public.is_admin());

  CREATE POLICY profiles_insert_own_customer ON public.profiles
    FOR INSERT TO authenticated
    WITH CHECK (id = auth.uid() AND role = 'customer');

  CREATE POLICY profiles_update_own_non_admin ON public.profiles
    FOR UPDATE TO authenticated
    USING (id = auth.uid())
    WITH CHECK (
      id = auth.uid()
      AND role = public.current_profile_role()
      AND role <> 'admin'
    );

  CREATE POLICY profiles_update_admin ON public.profiles
    FOR UPDATE TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

  -- VEHICLES: preserve existing public SELECT policy; drop unsafe write/ALL policies
  FOR v_pol IN
    SELECT policyname FROM pg_policies
    WHERE schemaname = 'public'
      AND tablename = 'vehicles'
      AND cmd IN ('INSERT', 'UPDATE', 'DELETE', 'ALL')
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.vehicles', v_pol.policyname);
  END LOOP;

  IF NOT EXISTS (
    SELECT 1 FROM pg_policies
    WHERE schemaname = 'public' AND tablename = 'vehicles' AND cmd = 'SELECT'
  ) THEN
    CREATE POLICY vehicles_public_select ON public.vehicles
      FOR SELECT TO anon, authenticated
      USING (true);
  END IF;

  CREATE POLICY vehicles_admin_insert ON public.vehicles
    FOR INSERT TO authenticated
    WITH CHECK (public.is_admin());

  CREATE POLICY vehicles_admin_update ON public.vehicles
    FOR UPDATE TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

  CREATE POLICY vehicles_admin_delete ON public.vehicles
    FOR DELETE TO authenticated
    USING (public.is_admin());

  -- BOOKINGS: clean out conflicting permissive policies (including legacy UPDATE/ALL)
  FOR v_pol IN
    SELECT policyname FROM pg_policies
    WHERE schemaname = 'public' AND tablename = 'bookings'
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.bookings', v_pol.policyname);
  END LOOP;

  CREATE POLICY bookings_select_own_or_admin ON public.bookings
    FOR SELECT TO authenticated
    USING (user_id = auth.uid() OR public.is_admin());

  CREATE POLICY bookings_insert_own ON public.bookings
    FOR INSERT TO authenticated
    WITH CHECK (
      public.is_admin()
      OR (
        user_id = auth.uid()
        AND status = 'Reserved'
        AND pickup_inspection IS NULL
        AND return_inspection IS NULL
      )
    );

  CREATE POLICY bookings_update_admin ON public.bookings
    FOR UPDATE TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());

  CREATE POLICY bookings_delete_admin ON public.bookings
    FOR DELETE TO authenticated
    USING (public.is_admin());

  -- RECEIPTS: clean out conflicting policies; allow owner/admin SELECT, admin-only write
  FOR v_pol IN
    SELECT policyname FROM pg_policies
    WHERE schemaname = 'public' AND tablename = 'receipts'
  LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.receipts', v_pol.policyname);
  END LOOP;

  CREATE POLICY receipts_select_own_or_admin ON public.receipts
    FOR SELECT TO authenticated
    USING (user_id = auth.uid() OR public.is_admin());

  CREATE POLICY receipts_insert_admin_only ON public.receipts
    FOR INSERT TO authenticated
    WITH CHECK (public.is_admin());

  CREATE POLICY receipts_update_admin ON public.receipts
    FOR UPDATE TO authenticated
    USING (public.is_admin())
    WITH CHECK (public.is_admin());
END $$;

-- -----------------------------------------------------------------------------
-- 8. SUPABASE STORAGE BUCKET & INSPECTION PHOTO POLICIES (`inspection-photos`)
--    Object path format used by backend: `{user_id}/{booking_id}/{stage}/{side}-{id}.{ext}`
-- -----------------------------------------------------------------------------
INSERT INTO storage.buckets (id, name, public)
SELECT 'inspection-photos', 'inspection-photos', false
WHERE NOT EXISTS (
  SELECT 1 FROM storage.buckets WHERE id = 'inspection-photos'
);

-- Clean up any existing `storage.objects` policies specific to `inspection-photos`
-- (leaving all other buckets' policies untouched), then create hardened policies.
DO $$
DECLARE
  v_pol record;
  v_expr text;
BEGIN
  FOR v_pol IN
    SELECT policyname, qual, with_check
    FROM pg_policies
    WHERE schemaname = 'storage'
      AND tablename = 'objects'
  LOOP
    v_expr := COALESCE(v_pol.qual, '') || ' ' || COALESCE(v_pol.with_check, '');

    IF v_pol.policyname LIKE 'inspection_photos_%'
       OR v_expr ILIKE '%inspection-photos%' THEN
      IF v_expr ~* 'bucket_id(?:\s*\)*::\w+\)*|\s)*(?:in\s*\(|=\s*ANY\s*\()'
         OR EXISTS (
           SELECT 1
           FROM regexp_matches(v_expr, 'bucket_id(?:\s*\)*::\w+\)*|\s)*=\s*''([^'']+)''', 'gi') AS m
           WHERE lower(m[1]) <> 'inspection-photos'
         ) THEN
        RAISE EXCEPTION
          'Migration halted: storage.objects policy % targets inspection-photos alongside another bucket. Split it manually to avoid altering other buckets.',
          v_pol.policyname;
      END IF;

      EXECUTE format('DROP POLICY IF EXISTS %I ON storage.objects', v_pol.policyname);
    END IF;
  END LOOP;

  CREATE POLICY inspection_photos_upload_auth ON storage.objects
    FOR INSERT TO authenticated
    WITH CHECK (
      bucket_id = 'inspection-photos'
      AND ((storage.foldername(name))[1] = auth.uid()::text OR public.is_admin())
    );

  CREATE POLICY inspection_photos_read_own_or_admin ON storage.objects
    FOR SELECT TO authenticated
    USING (
      bucket_id = 'inspection-photos'
      AND ((storage.foldername(name))[1] = auth.uid()::text OR public.is_admin())
    );

  CREATE POLICY inspection_photos_update_own_or_admin ON storage.objects
    FOR UPDATE TO authenticated
    USING (
      bucket_id = 'inspection-photos'
      AND ((storage.foldername(name))[1] = auth.uid()::text OR public.is_admin())
    )
    WITH CHECK (
      bucket_id = 'inspection-photos'
      AND ((storage.foldername(name))[1] = auth.uid()::text OR public.is_admin())
    );

  CREATE POLICY inspection_photos_delete_own_or_admin ON storage.objects
    FOR DELETE TO authenticated
    USING (
      bucket_id = 'inspection-photos'
      AND ((storage.foldername(name))[1] = auth.uid()::text OR public.is_admin())
    );
END $$;
