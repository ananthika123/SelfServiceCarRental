-- FleetPass / Self-Service Car
-- Safe idempotent seed for 12 Realistic Indian Rental Vehicles (INR daily rates & deposits)
-- IMPORTANT: Run manually in Supabase SQL Editor AFTER 001, 002, and 005.
-- Reuses existing studio vehicle images under /vehicles/*.jpg.
-- Uses WHERE NOT EXISTS + ON CONFLICT (plate) DO NOTHING so existing vehicles are NEVER deleted or overwritten.

INSERT INTO public.vehicles (
    brand,
    model,
    year,
    category,
    transmission,
    fuel_type,
    seats,
    price_per_day,
    registration_number,
    is_available,
    name,
    daily_rate,
    deposit_amount,
    hub,
    plate,
    odometer_km,
    fuel_level,
    status,
    image_url,
    powertrain,
    efficiency,
    features,
    description
)
SELECT
    s.brand,
    s.model,
    s.year,
    s.category,
    s.transmission,
    s.fuel_type,
    s.seats,
    s.daily_rate,
    s.plate,
    true,
    trim(s.brand || ' ' || s.model),
    s.daily_rate,
    s.deposit_amount,
    s.hub,
    s.plate,
    s.odometer_km,
    s.fuel_level,
    'Available',
    s.image_url,
    s.powertrain,
    s.efficiency,
    to_jsonb(s.features),
    s.description
FROM (
    VALUES
        (
            'Maruti Suzuki', 'Swift', 2025, 'Hatchback', 'Manual', 'Petrol', 5,
            1899.00, 5000.00, 'Bengaluru Airport · Terminal 1', 'KA01FP1024', 12450, 92,
            '/vehicles/compact-slate.jpg',
            '1.2L Z-Series DualJet Petrol · 82 PS', '24.8 km/l',
            ARRAY['Digital Key Ready', 'Apple CarPlay / Android Auto', 'Rear Parking Camera', 'Dual Airbags'],
            'Agile city hatchback tuned for seamless Bengaluru airport pickup and fuel-efficient urban commutes.'
        ),
        (
            'Hyundai', 'i20', 2025, 'Hatchback', 'Automatic', 'Petrol', 5,
            2199.00, 5000.00, 'Mumbai Airport · Terminal 2', 'MH02FP2048', 9840, 88,
            '/vehicles/compact-slate.jpg',
            '1.2L Kappa IVT Automatic · 88 PS', '20.2 km/l',
            ARRAY['Digital Key Ready', 'Electric Sunroof', 'Bose Audio', 'Wireless Charger'],
            'Premium automatic hatchback with effortless traffic cruising, crisp infotainment, and compact parking agility.'
        ),
        (
            'Tata', 'Altroz', 2025, 'Hatchback', 'Manual', 'Diesel', 5,
            2099.00, 5000.00, 'Pune · Hinjawadi IT Hub', 'MH12FP3072', 14320, 85,
            '/vehicles/hybrid-blue.jpg',
            '1.5L Revotorq Turbo Diesel · 90 PS', '23.6 km/l',
            ARRAY['5-Star GNCAP Rated', 'Digital Key Ready', '90° Opening Doors', 'Cruise Control'],
            '5-star safety-rated diesel hatchback delivering refined highway torque and standout highway mileage.'
        ),
        (
            'Maruti Suzuki', 'Baleno', 2025, 'Hatchback', 'Automatic', 'Petrol', 5,
            2049.00, 5000.00, 'Hyderabad Airport · Shamshabad', 'TS07FP4096', 11200, 94,
            '/vehicles/sedan-silver.jpg',
            '1.2L DualJet AGS Automatic · 90 PS', '22.9 km/l',
            ARRAY['360° Surround Camera', 'Head-Up Display', 'Digital Key Ready', 'Auto Climate Control'],
            'Spacious premium hatchback equipped with a 360-degree camera and ultra-smooth AGS automatic gearbox.'
        ),
        (
            'Hyundai', 'Verna', 2025, 'Sedan', 'Automatic', 'Petrol', 5,
            2999.00, 5000.00, 'Delhi IGI Airport · Terminal 3', 'DL01FP5120', 10650, 90,
            '/vehicles/luxury-black.jpg',
            '1.5L Turbo GDi DCT · 160 PS', '20.6 km/l',
            ARRAY['ADAS Level 2', 'Ventilated Front Seats', 'Digital Key Ready', 'Dual 10.25" Displays'],
            'Executive fastback sedan pairing turbo-petrol performance with ADAS driver assistance and ventilated seating.'
        ),
        (
            'Honda', 'City', 2025, 'Sedan', 'Automatic', 'Petrol', 5,
            3199.00, 5000.00, 'Chennai Airport · Domestic Hub', 'TN09FP6144', 15480, 87,
            '/vehicles/sedan-silver.jpg',
            '1.5L i-VTEC CVT · 121 PS', '18.4 km/l',
            ARRAY['Honda Sensing ADAS', 'LaneWatch Camera', 'Digital Key Ready', 'Rear Sunshade'],
            'Chauffeur-grade rear legroom with whisper-quiet CVT refinement for intercity business travel.'
        ),
        (
            'Tata', 'Nexon', 2025, 'Compact SUV', 'Automatic', 'Petrol', 5,
            2799.00, 6000.00, 'Bengaluru · Indiranagar Express Bay', 'KA03FP7168', 8920, 91,
            '/vehicles/hybrid-blue.jpg',
            '1.2L Revotron Turbo DCA · 120 PS', '17.4 km/l',
            ARRAY['5-Star Safety Rating', '360° Blind View Monitor', 'Digital Key Ready', 'JBL Surround Audio'],
            'Versatile Indian compact SUV with high ground clearance, 360-degree surround cameras, and confident posture.'
        ),
        (
            'Hyundai', 'Creta', 2025, 'SUV', 'Automatic', 'Diesel', 5,
            3499.00, 7500.00, 'Delhi NCR · CyberHub Gurugram', 'HR26FP8192', 13200, 89,
            '/vehicles/suv-navy.jpg',
            '1.5L CRDi Diesel 6-AT · 116 PS', '19.1 km/l',
            ARRAY['Panoramic Sunroof', 'Ventilated Seats', 'ADAS Level 2', 'Digital Key Ready'],
            'India’s benchmark mid-size diesel SUV combining panoramic comfort with effortless expressway range.'
        ),
        (
            'Kia', 'Seltos', 2025, 'SUV', 'Automatic', 'Petrol', 5,
            3699.00, 7500.00, 'Mumbai · Bandra Kurla Complex', 'MH01FP8450', 7640, 95,
            '/vehicles/luxury-black.jpg',
            '1.5L T-GDi Turbo 7DCT · 160 PS', '17.9 km/l',
            ARRAY['Dual-Zone Climate', 'Panoramic Sunroof', 'Digital Key Ready', 'Bose 8-Speaker Audio'],
            'Sporty urban SUV with crisp dual-screen cockpit, strong turbo acceleration, and connected lock control.'
        ),
        (
            'Mahindra', 'XUV700', 2025, 'Mid-Size SUV', 'Automatic', 'Diesel', 7,
            4499.00, 7500.00, 'Pune Airport · Lohegaon Hub', 'MH14FP9012', 16100, 86,
            '/vehicles/suv-navy.jpg',
            '2.2L mHawk Diesel AT · 185 PS', '16.6 km/l',
            ARRAY['7-Seater Cabin', 'AdrenoX Connected Cockpit', 'ADAS Level 2', 'Skyroof'],
            'Flagship 7-seater highway tourer engineered for family road trips and executive group transfers.'
        ),
        (
            'Tata', 'Nexon EV', 2025, 'Electric SUV', 'Automatic', 'Electric', 5,
            3299.00, 8000.00, 'Bengaluru Airport · EV Fast Bay 04', 'KA05EV1108', 6420, 96,
            '/vehicles/ev-white.jpg',
            '45 kWh High-Density EV · 489 km ARAI', '489 km range',
            ARRAY['Zero Tailpipe Emissions', 'V2L Power Output', 'Digital Key Ready', 'Regen Paddle Shifters'],
            'Clean electric compact SUV ideal for silent zero-emission city and airport runs with DC fast charging.'
        ),
        (
            'MG', 'ZS EV', 2025, 'Electric SUV', 'Automatic', 'Electric', 5,
            3899.00, 8000.00, 'Hyderabad · HITEC City EV Hub', 'TS09EV2216', 5980, 93,
            '/vehicles/ev-white.jpg',
            '50.3 kWh Prismatic EV · 461 km Range', '461 km range',
            ARRAY['Panoramic Skyroof', 'i-SMART Digital Key', 'PM 2.5 Air Filter', '360° Camera'],
            'Plush long-range electric SUV featuring full-glass skyroof, DC fast charge compatibility, and cabin air filtration.'
        )
) AS s(
    brand, model, year, category, transmission, fuel_type, seats,
    daily_rate, deposit_amount, hub, plate, odometer_km, fuel_level,
    image_url, powertrain, efficiency, features, description
)
WHERE NOT EXISTS (
    SELECT 1
      FROM public.vehicles existing
     WHERE existing.plate = s.plate
        OR existing.registration_number = s.plate
)
ON CONFLICT (plate) DO NOTHING;
