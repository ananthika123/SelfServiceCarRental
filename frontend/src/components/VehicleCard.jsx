import { Fuel, MapPin, Settings2, ShieldCheck, Users } from 'lucide-react'
import { Link } from 'react-router-dom'
import { formatINR, resolveSecurityDepositINR } from '../utils/currency'
import { StatusBadge } from './StatusBadge'

export function VehicleCard({ vehicle }) {
  const isBookable = vehicle.status === 'Available'
  const deposit = resolveSecurityDepositINR(vehicle.category, vehicle.depositAmount)

  return (
    <article className="vehicle-card">
      <div className="vehicle-image-wrap">
        <img src={vehicle.image} alt={vehicle.name} loading="lazy" />
        <div className="vehicle-image-badge">
          <StatusBadge status={vehicle.status} />
        </div>
      </div>

      <div className="vehicle-card-body">
        <div className="row-between" style={{ alignItems: 'flex-start', gap: 10 }}>
          <div style={{ minWidth: 0 }}>
            <div
              style={{
                fontSize: 12,
                fontWeight: 600,
                color: 'var(--blue-600)',
              }}
            >
              {vehicle.category} · {vehicle.year}
            </div>
            <h3
              style={{
                margin: '2px 0 0',
                fontSize: 17,
                fontWeight: 700,
                color: 'var(--navy-900)',
                lineHeight: 1.25,
              }}
            >
              {vehicle.name}
            </h3>
          </div>
          <div style={{ textAlign: 'right', flexShrink: 0 }}>
            <span className="price-tag tabular">{formatINR(vehicle.dailyRate)}</span>
            <span className="price-unit">/day</span>
          </div>
        </div>

        <div className="vehicle-meta-row">
          <span className="vehicle-meta-item">
            <Users size={14} /> {vehicle.seats} seats
          </span>
          <span className="vehicle-meta-item">
            <Settings2 size={14} /> {vehicle.transmission}
          </span>
          <span className="vehicle-meta-item">
            <Fuel size={14} /> {vehicle.fuelType} ({vehicle.fuelLevel}%)
          </span>
        </div>

        <div
          className="vehicle-meta-item"
          style={{ fontSize: 12, color: 'var(--slate-500)' }}
        >
          <MapPin size={14} /> <span>{vehicle.hub}</span>
        </div>

        <div
          className="vehicle-meta-item"
          style={{ fontSize: 12, color: 'var(--slate-600)' }}
        >
          <ShieldCheck size={14} style={{ color: 'var(--blue-600)' }} />
          <span>Refundable Deposit: {formatINR(deposit)} · Plate {vehicle.plate}</span>
        </div>

        <div
          className="row-between"
          style={{ marginTop: 'auto', paddingTop: 6 }}
        >
          <Link
            to={`/vehicles/${vehicle.id}`}
            className={`btn ${isBookable ? 'btn-primary' : 'btn-secondary'}`}
            style={{ width: '100%' }}
          >
            {isBookable ? 'Select & Book' : 'View Vehicle Details'}
          </Link>
        </div>
      </div>
    </article>
  )
}
