-- =============================================================================
-- FleetPass Migration 004 — Mobile Vehicle Unlock Events & Audit Trail
--
-- Non-destructive additive migration. Stores every successful, denied,
-- duplicate, and failed vehicle unlock attempt with foreign keys to
-- public.vehicles, public.bookings, and auth.users.
-- =============================================================================

CREATE TABLE IF NOT EXISTS public.vehicle_unlock_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  vehicle_id uuid NOT NULL REFERENCES public.vehicles(id) ON DELETE CASCADE,
  booking_id uuid REFERENCES public.bookings(id) ON DELETE SET NULL,
  customer_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  lock_status text NOT NULL CHECK (
    lock_status IN ('Locked', 'Unlocking', 'Unlocked', 'Access Denied')
  ),
  unlock_result text NOT NULL CHECK (
    unlock_result IN ('success', 'denied', 'already_unlocked', 'failed')
  ),
  failure_reason text,
  adapter_mode text NOT NULL DEFAULT 'simulated_smart_lock',
  command_id text NOT NULL CHECK (length(trim(command_id)) > 0),
  unlocked_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_vehicle_unlock_events_vehicle_time
  ON public.vehicle_unlock_events (vehicle_id, unlocked_at DESC);

CREATE INDEX IF NOT EXISTS idx_vehicle_unlock_events_customer_time
  ON public.vehicle_unlock_events (customer_id, unlocked_at DESC);

CREATE INDEX IF NOT EXISTS idx_vehicle_unlock_events_booking_time
  ON public.vehicle_unlock_events (booking_id, unlocked_at DESC);

ALTER TABLE public.vehicle_unlock_events ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.vehicle_unlock_events FROM anon;
REVOKE UPDATE, DELETE ON public.vehicle_unlock_events FROM authenticated;
GRANT SELECT, INSERT ON public.vehicle_unlock_events TO authenticated;

DO $$
BEGIN
  DROP POLICY IF EXISTS vehicle_unlock_events_select_own_or_admin ON public.vehicle_unlock_events;
  CREATE POLICY vehicle_unlock_events_select_own_or_admin
    ON public.vehicle_unlock_events
    FOR SELECT TO authenticated
    USING (
      customer_id = auth.uid()
      OR EXISTS (
        SELECT 1 FROM public.profiles p
        WHERE p.id = auth.uid() AND p.role IN ('admin', 'fleet_manager')
      )
    );

  DROP POLICY IF EXISTS vehicle_unlock_events_insert_own ON public.vehicle_unlock_events;
  CREATE POLICY vehicle_unlock_events_insert_own
    ON public.vehicle_unlock_events
    FOR INSERT TO authenticated
    WITH CHECK (
      customer_id = auth.uid()
      AND (
        booking_id IS NULL
        OR EXISTS (
          SELECT 1 FROM public.bookings b
          WHERE b.id = booking_id AND b.user_id = auth.uid()
        )
      )
    );
END $$;
