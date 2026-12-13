export function StatCard({ label, value, hint, icon: Icon }) {
  return (
    <div className="card">
      <div className="row-between" style={{ marginBottom: 10 }}>
        <span
          style={{
            fontSize: 13,
            fontWeight: 600,
            color: 'var(--slate-500)',
          }}
        >
          {label}
        </span>
        {Icon && (
          <span
            style={{
              width: 34,
              height: 34,
              borderRadius: 10,
              background: 'var(--blue-50)',
              color: 'var(--blue-600)',
              display: 'grid',
              placeItems: 'center',
            }}
          >
            <Icon size={17} />
          </span>
        )}
      </div>
      <div
        className="tabular"
        style={{
          fontSize: 26,
          fontWeight: 700,
          color: 'var(--navy-900)',
          letterSpacing: '-0.02em',
        }}
      >
        {value}
      </div>
      {hint && (
        <div style={{ fontSize: 12, color: 'var(--slate-500)', marginTop: 4 }}>
          {hint}
        </div>
      )}
    </div>
  )
}
