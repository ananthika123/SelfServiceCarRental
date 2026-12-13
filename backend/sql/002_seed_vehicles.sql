-- =============================================================================
-- Safe, Idempotent Vehicle Seed Migration (002)
-- Run AFTER `001_initial_schema_alignment.sql` in Supabase SQL Editor.
--
-- Features:
--   1. Populates BOTH existing Supabase columns (`brand`, `model`, `price_per_day`,
--      `registration_number`, `is_available`) AND aligned API columns
--      (`daily_rate`, `plate`, `status`, `hub`, `odometer_km`, `fuel_level`, etc.).
--   2. Never overwrites or deletes existing vehicle records.
--   3. Prevents duplicates safely on both `plate` and `registration_number`
--      using `WHERE NOT EXISTS` plus `ON CONFLICT (plate) DO NOTHING`.
-- =============================================================================

INSERT INTO public.vehicles (
  name,
  brand,
  model,
  year,
  category,
  transmission,
  fuel_type,
  seats,
  price_per_day,
  daily_rate,
  hub,
  registration_number,
  plate,
  odometer_km,
  fuel_level,
  is_available,
  status,
  image_url,
  powertrain,
  efficiency,
  features,
  description
)
SELECT
  seed.name,
  seed.brand,
  seed.model,
  seed.year,
  seed.category,
  seed.transmission,
  seed.fuel_type,
  seed.seats,
  seed.price_per_day,
  seed.daily_rate,
  seed.hub,
  seed.registration_number,
  seed.plate,
  seed.odometer_km,
  seed.fuel_level,
  seed.is_available,
  seed.status,
  seed.image_url,
  seed.powertrain,
  seed.efficiency,
  seed.features,
  seed.description
FROM (
  VALUES
    (
      'BMW 330i xDrive', 'BMW', '330i xDrive', 2025, 'Executive Sedan', 'Automatic', 'Petrol', 5,
      6800.00, 6800.00, 'Terminal A · Bay 14', 'NAV-4082', 'NAV-4082', 18420, 92, true, 'Available',
      '/vehicles/sedan-silver.jpg', '2.0L TwinPower Turbo · 255 hp', '14.5 km/l Combined',
      '["Digital Key Plus", "360° Surround Sensors", "Wireless CarPlay", "Adaptive Cruise"]'::jsonb,
      'Refined executive sedan built for effortless airport pickup with contactless smartphone unlock and telematics fuel tracking.'
    ),
    (
      'Volvo XC60 Recharge', 'Volvo', 'XC60 Recharge', 2025, 'Midsize SUV', 'Automatic', 'Hybrid', 5,
      9200.00, 9200.00, 'Downtown Hub · Level 2', 'VLV-9120', 'VLV-9120', 12350, 88, true, 'Available',
      '/vehicles/suv-navy.jpg', 'T8 Plug-In Hybrid · 455 hp', '26.8 km/l Combined',
      '["Pilot Assist", "Panoramic Roof", "All-Wheel Drive", "Smart Cargo Sensors"]'::jsonb,
      'Spacious Scandinavian hybrid SUV with generous luggage capacity and automated pre-trip battery & fuel diagnostics.'
    ),
    (
      'Polestar 2 Long Range', 'Polestar', '2 Long Range', 2025, 'Electric', 'Automatic', 'Electric', 5,
      7500.00, 7500.00, 'Terminal B · EV Zone 04', 'EVN-7731', 'EVN-7731', 9140, 95, true, 'Available',
      '/vehicles/ev-white.jpg', 'Dual Motor AWD · 421 hp', '507 km WLTP Range',
      '["Zero-Emission EV", "Google Built-In", "Fast Charge Included", "Pixel LED Headlights"]'::jsonb,
      'All-electric performance fastback with instant digital key access and real-time battery state-of-charge verification.'
    ),
    (
      'Volkswagen Golf GTI', 'Volkswagen', 'Golf GTI', 2025, 'Compact', 'Automatic', 'Petrol', 5,
      4200.00, 4200.00, 'City Center · Bay 03', 'GTI-2204', 'GTI-2204', 24680, 85, true, 'Available',
      '/vehicles/compact-slate.jpg', '2.0L TSI · 241 hp', '13.6 km/l Combined',
      '["Sport Suspension", "Digital Cockpit Pro", "Park Distance Control", "Heated Seats"]'::jsonb,
      'Agile city hatchback ideal for short urban hops with compact parking footprint and rapid turnaround inspection.'
    ),
    (
      'Porsche Macan S', 'Porsche', 'Macan S', 2025, 'Luxury SUV', 'Automatic', 'Petrol', 5,
      12500.00, 12500.00, 'VIP Lounge · Bay 01', 'PRC-8810', 'PRC-8810', 6890, 100, true, 'Available',
      '/vehicles/luxury-black.jpg', '2.9L Twin-Turbo V6 · 375 hp', '9.8 km/l Combined',
      '["Air Suspension", "BOSE Surround", "Leather Sport Interior", "Priority Express Bay"]'::jsonb,
      'Flagship performance crossover maintained to concierge standards with priority express bay pickup and return.'
    ),
    (
      'Lexus NX 350h', 'Lexus', 'NX 350h', 2025, 'Midsize SUV', 'Automatic', 'Hybrid', 5,
      8500.00, 8500.00, 'Terminal A · Bay 07', 'LEX-5519', 'LEX-5519', 15210, 78, false, 'Maintenance',
      '/vehicles/hybrid-blue.jpg', '2.5L Self-Charging Hybrid · 240 hp', '16.5 km/l Combined',
      '["Lexus Safety System+ 3.0", "14-inch Touchscreen", "Power Tailgate", "Quiet Cabin"]'::jsonb,
      'Ultra-smooth self-charging hybrid SUV currently scheduled for routine brake & tire tread verification.'
    )
) AS seed(
  name, brand, model, year, category, transmission, fuel_type, seats,
  price_per_day, daily_rate, hub, registration_number, plate, odometer_km,
  fuel_level, is_available, status, image_url, powertrain, efficiency, features, description
)
WHERE NOT EXISTS (
  SELECT 1
  FROM public.vehicles existing
  WHERE existing.plate = seed.plate
     OR existing.registration_number = seed.registration_number
)
ON CONFLICT (plate) DO NOTHING;
