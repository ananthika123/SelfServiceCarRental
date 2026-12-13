import { Search } from 'lucide-react'
import { useMemo, useState } from 'react'
import { AppLayout } from '../components/AppLayout'
import { VehicleCard } from '../components/VehicleCard'
import { useRental } from '../context/useRental'

export function VehiclesPage() {
  const { vehicles, dataLoading, syncFromBackend } = useRental()
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState('All')
  const [fuel, setFuel] = useState('All')
  const [availableOnly, setAvailableOnly] = useState(false)

  const categories = useMemo(
    () => ['All', ...new Set(vehicles.map((v) => v.category))],
    [vehicles],
  )
  const fuelTypes = useMemo(
    () => ['All', ...new Set(vehicles.map((v) => v.fuelType))],
    [vehicles],
  )

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return vehicles.filter((v) => {
      if (availableOnly && v.status !== 'Available') return false
      if (category !== 'All' && v.category !== category) return false
      if (fuel !== 'All' && v.fuelType !== fuel) return false
      if (!q) return true
      return (
        v.name.toLowerCase().includes(q) ||
        v.hub.toLowerCase().includes(q) ||
        v.plate.toLowerCase().includes(q) ||
        v.category.toLowerCase().includes(q)
      )
    })
  }, [vehicles, query, category, fuel, availableOnly])

  return (
    <AppLayout
      title="Available Vehicle Selection"
      subtitle="Choose a fleet vehicle for instant contactless self-service pickup."
    >
      <div className="stack-lg">
        <section className="card">
          <div className="grid-4" style={{ alignItems: 'end' }}>
            <div className="field">
              <label htmlFor="fleet-search">Search Model, Hub, or Plate</label>
              <div style={{ position: 'relative' }}>
                <Search
                  size={15}
                  style={{
                    position: 'absolute',
                    left: 11,
                    top: '50%',
                    transform: 'translateY(-50%)',
                    color: 'var(--slate-500)',
                  }}
                />
                <input
                  id="fleet-search"
                  type="text"
                  className="input"
                  style={{ paddingLeft: 34 }}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="Creta, Swift, Nexon EV, Bengaluru..."
                />
              </div>
            </div>

            <div className="field">
              <label htmlFor="fleet-category">Category</label>
              <select
                id="fleet-category"
                className="select"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
              >
                {categories.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </div>

            <div className="field">
              <label htmlFor="fleet-fuel">Powertrain</label>
              <select
                id="fleet-fuel"
                className="select"
                value={fuel}
                onChange={(e) => setFuel(e.target.value)}
              >
                {fuelTypes.map((f) => (
                  <option key={f} value={f}>
                    {f}
                  </option>
                ))}
              </select>
            </div>

            <div className="row-between" style={{ paddingBottom: 4 }}>
              <label
                className="row-gap"
                style={{ fontSize: 13, fontWeight: 600, cursor: 'pointer' }}
              >
                <input
                  type="checkbox"
                  checked={availableOnly}
                  onChange={(e) => setAvailableOnly(e.target.checked)}
                />
                Available only
              </label>

              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => {
                  setQuery('')
                  setCategory('All')
                  setFuel('All')
                  setAvailableOnly(false)
                }}
              >
                Clear
              </button>
            </div>
          </div>
        </section>

        <div className="row-between">
          <span style={{ fontSize: 13, color: 'var(--slate-600)' }}>
            Showing <strong>{filtered.length}</strong> of {vehicles.length}{' '}
            vehicles
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={() => syncFromBackend(true)}
            disabled={dataLoading}
          >
            {dataLoading ? 'Loading...' : 'Refresh Fleet'}
          </button>
        </div>

        {dataLoading && vehicles.length === 0 ? (
          <div className="card" style={{ textAlign: 'center', padding: 40 }}>
            Loading available fleet vehicles...
          </div>
        ) : vehicles.length === 0 ? (
          <div className="card" style={{ textAlign: 'center', padding: 40 }}>
            <h3 style={{ margin: '0 0 8px', color: 'var(--navy-900)' }}>
              No vehicles currently available
            </h3>
            <p style={{ margin: '0 0 14px', color: 'var(--slate-500)' }}>
              Check back shortly or contact our rental desk for fleet availability.
            </p>
          </div>
        ) : filtered.length === 0 ? (
          <div className="card" style={{ textAlign: 'center', padding: 40 }}>
            <h3 style={{ margin: '0 0 6px', color: 'var(--navy-900)' }}>
              No vehicles match your filters
            </h3>
            <p style={{ margin: 0, color: 'var(--slate-500)' }}>
              Try clearing your search or disabling the Available only toggle.
            </p>
          </div>
        ) : (
          <section className="grid-3">
            {filtered.map((vehicle) => (
              <VehicleCard key={vehicle.id} vehicle={vehicle} />
            ))}
          </section>
        )}
      </div>
    </AppLayout>
  )
}
