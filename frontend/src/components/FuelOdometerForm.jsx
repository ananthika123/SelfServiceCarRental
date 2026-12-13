import { Fuel, Gauge } from 'lucide-react'

const FUEL_PRESETS = [25, 50, 75, 90, 100]

export function FuelOdometerForm({
  odometerKm,
  onOdometerChange,
  fuelLevel,
  onFuelChange,
  minOdometerKm = 0,
  odometerError = '',
  fuelError = '',
  fuelLabel = 'Fuel / Charge Level (%)',
}) {
  return (
    <div className="grid-2">
      <div className="field">
        <label htmlFor="odometer-input">
          <span className="row-gap" style={{ gap: 6 }}>
            <Gauge size={15} /> Odometer Reading (km)
          </span>
        </label>
        <input
          id="odometer-input"
          type="number"
          min={minOdometerKm}
          step="1"
          className="input tabular"
          value={odometerKm}
          onChange={(e) => onOdometerChange(e.target.value)}
          placeholder={`Minimum ${minOdometerKm} km`}
        />
        <span style={{ fontSize: 12, color: 'var(--slate-500)' }}>
          {minOdometerKm > 0
            ? `Must be at least pickup baseline (${minOdometerKm.toLocaleString()} km).`
            : 'Enter exact dashboard odometer reading.'}
        </span>
        {odometerError && <span className="field-error">{odometerError}</span>}
      </div>

      <div className="field">
        <label htmlFor="fuel-range-input">
          <span className="row-between">
            <span className="row-gap" style={{ gap: 6 }}>
              <Fuel size={15} /> {fuelLabel}
            </span>
            <strong className="tabular" style={{ color: 'var(--navy-900)' }}>
              {fuelLevel}%
            </strong>
          </span>
        </label>
        <input
          id="fuel-range-input"
          type="range"
          min="0"
          max="100"
          step="1"
          value={fuelLevel}
          onChange={(e) => onFuelChange(Number(e.target.value))}
          style={{ accentColor: 'var(--blue-600)', margin: '8px 0' }}
        />
        <div className="fuel-presets">
          {FUEL_PRESETS.map((preset) => (
            <button
              key={preset}
              type="button"
              className={`fuel-preset-btn tabular ${Number(fuelLevel) === preset ? 'selected' : ''}`}
              onClick={() => onFuelChange(preset)}
            >
              {preset}%
            </button>
          ))}
        </div>
        {fuelError && <span className="field-error">{fuelError}</span>}
      </div>
    </div>
  )
}
