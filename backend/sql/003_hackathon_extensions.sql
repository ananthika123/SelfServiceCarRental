-- =============================================================================
-- FleetPass Hackathon Extensions (003) — Non-Destructive Additive Migration
--
-- Extends existing Supabase tables safely without modifying `profiles`,
-- `vehicles`, `bookings`, or `receipts` data or breaking 001/002.
-- Adds support for:
--   - `fleet_manager` role helper alongside `admin`
--   - `driving_licences`
--   - `parking_bays`
--   - `digital_key_sessions`
--   - `maintenance_records`
--   - `notifications`
-- =============================================================================

CREATE OR REPLACE FUNCTION public.is_fleet_or_admin()
RETURNS boolean
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = public
AS $$
  SELECT COALESCE(
    (SELECT role IN ('admin', 'fleet_manager') FROM public.profiles WHERE id = auth.uid() LIMIT 1),
    false
  );
$$;

REVOKE ALL ON FUNCTION public.is_fleet_or_admin() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.is_fleet_or_admin() TO authenticated;

CREATE TABLE IF NOT EXISTS public.driving_licences (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid UNIQUE NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  masked_number text NOT NULL,
  issuing_country text NOT NULL DEFAULT 'US',
  expiry_date date NOT NULL,
  front_photo_path text,
  back_photo_path text,
  verification_status text NOT NULL DEFAULT 'pending',
  verification_mode text NOT NULL DEFAULT 'simulated',
  notes text,
  verified_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.driving_licences ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.driving_licences FROM anon;
GRANT SELECT, INSERT, UPDATE ON public.driving_licences TO authenticated;

CREATE TABLE IF NOT EXISTS public.parking_bays (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  hub text NOT NULL,
  bay_code text NOT NULL,
  level text NOT NULL DEFAULT 'Level 1',
  ev_charger boolean NOT NULL DEFAULT false,
  status text NOT NULL DEFAULT 'Available',
  assigned_vehicle_id uuid REFERENCES public.vehicles(id) ON DELETE SET NULL,
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (hub, bay_code)
);

ALTER TABLE public.parking_bays ENABLE ROW LEVEL SECURITY;
REVOKE INSERT, UPDATE, DELETE ON public.parking_bays FROM anon;
GRANT SELECT ON public.parking_bays TO anon, authenticated;
GRANT INSERT, UPDATE, DELETE ON public.parking_bays TO authenticated;

CREATE TABLE IF NOT EXISTS public.digital_key_sessions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  booking_id uuid NOT NULL REFERENCES public.bookings(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  vehicle_id uuid NOT NULL REFERENCES public.vehicles(id) ON DELETE RESTRICT,
  token_hash text UNIQUE NOT NULL,
  adapter_mode text NOT NULL DEFAULT 'simulated_smart_lock',
  status text NOT NULL DEFAULT 'issued',
  retry_count integer NOT NULL DEFAULT 0,
  expires_at timestamptz NOT NULL,
  used_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.digital_key_sessions ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.digital_key_sessions FROM anon;
GRANT SELECT, INSERT, UPDATE ON public.digital_key_sessions TO authenticated;

CREATE TABLE IF NOT EXISTS public.maintenance_records (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  vehicle_id uuid NOT NULL REFERENCES public.vehicles(id) ON DELETE CASCADE,
  reported_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
  reason text NOT NULL,
  severity text NOT NULL DEFAULT 'Medium',
  status text NOT NULL DEFAULT 'Open',
  approved_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz
);

ALTER TABLE public.maintenance_records ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.maintenance_records FROM anon;
GRANT SELECT, INSERT, UPDATE ON public.maintenance_records TO authenticated;

CREATE TABLE IF NOT EXISTS public.notifications (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  target_role text NOT NULL DEFAULT 'customer',
  user_id uuid REFERENCES auth.users(id) ON DELETE CASCADE,
  event_type text NOT NULL,
  title text NOT NULL,
  message text NOT NULL,
  is_read boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.notifications FROM anon;
GRANT SELECT, INSERT, UPDATE ON public.notifications TO authenticated;

-- Policies for extension tables
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename='driving_licences' AND policyname='licences_select_own_or_admin') THEN
    CREATE POLICY licences_select_own_or_admin ON public.driving_licences
      FOR SELECT TO authenticated
      USING (user_id = auth.uid() OR public.is_fleet_or_admin());
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename='driving_licences' AND policyname='licences_insert_own') THEN
    CREATE POLICY licences_insert_own ON public.driving_licences
      FOR INSERT TO authenticated
      WITH CHECK (user_id = auth.uid());
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename='driving_licences' AND policyname='licences_update_own_or_admin') THEN
    CREATE POLICY licences_update_own_or_admin ON public.driving_licences
      FOR UPDATE TO authenticated
      USING (user_id = auth.uid() OR public.is_fleet_or_admin())
      WITH CHECK (user_id = auth.uid() OR public.is_fleet_or_admin());
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename='parking_bays' AND policyname='parking_bays_public_select') THEN
    CREATE POLICY parking_bays_public_select ON public.parking_bays
      FOR SELECT TO anon, authenticated
      USING (true);
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename='parking_bays' AND policyname='parking_bays_admin_write') THEN
    CREATE POLICY parking_bays_admin_write ON public.parking_bays
      FOR ALL TO authenticated
      USING (public.is_fleet_or_admin())
      WITH CHECK (public.is_fleet_or_admin());
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename='digital_key_sessions' AND policyname='digital_keys_own_or_admin') THEN
    CREATE POLICY digital_keys_own_or_admin ON public.digital_key_sessions
      FOR ALL TO authenticated
      USING (user_id = auth.uid() OR public.is_fleet_or_admin())
      WITH CHECK (user_id = auth.uid() OR public.is_fleet_or_admin());
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename='maintenance_records' AND policyname='maintenance_fleet_or_admin') THEN
    CREATE POLICY maintenance_fleet_or_admin ON public.maintenance_records
      FOR ALL TO authenticated
      USING (public.is_fleet_or_admin())
      WITH CHECK (public.is_fleet_or_admin());
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname='public' AND tablename='notifications' AND policyname='notifications_own_or_role') THEN
    CREATE POLICY notifications_own_or_role ON public.notifications
      FOR SELECT TO authenticated
      USING (user_id = auth.uid() OR public.is_fleet_or_admin());
  END IF;
END $$;
