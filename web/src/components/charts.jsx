import { compact, count } from "./common"

function ceiling(value) {
  const magnitude = 10 ** Math.floor(Math.log10(value))
  return [1, 2, 2.5, 5, 10].map((step) => step * magnitude).find((step) => step >= value)
}

export function Legend({ series }) {
  return <ul className="legend">{series.map(({ key, label }) => <li key={key} className={key}>{label}</li>)}</ul>
}

export function BarChart({ label, columns, series }) {
  const totals = columns.map((column) => series.reduce((total, { key }) => total + column.values[key], 0))
  const max = ceiling(Math.max(...totals, 4))
  const every = Math.ceil(columns.length / 10)
  return <div className="chart" role="group" aria-label={label}>
    <div className="chart-axis" aria-hidden="true">{[max, max / 2, 0].map((tick) => <span key={tick}>{compact(tick)}</span>)}</div>
    <div className="chart-plot" style={{ "--columns": columns.length }}>
      {columns.map((column, index) => <div className={"chart-column" + (index >= columns.length / 2 ? " end" : "")} key={column.key} tabIndex={0}
        aria-label={column.title + ": " + series.map(({ key, label }) => count(column.values[key]) + " " + label.toLowerCase()).join(", ")}>
        <div className="chart-stack" style={{ height: (totals[index] / max) * 100 + "%" }}>
          {series.map(({ key }) => column.values[key] > 0 && <span key={key} className={key} style={{ flexGrow: column.values[key] }} />)}
        </div>
        <div className="chart-tip" aria-hidden="true">
          <strong>{column.title}</strong>
          {series.map(({ key, label }) => <span key={key} className={key}>{label}<b>{count(column.values[key])}</b></span>)}
        </div>
      </div>)}
    </div>
    <div className="chart-labels" aria-hidden="true" style={{ "--columns": columns.length }}>
      {columns.map((column, index) => <span key={column.key}>{(columns.length - 1 - index) % every === 0 ? column.label : ""}</span>)}
    </div>
  </div>
}

export function ShareBar({ value, total }) {
  return <span className="share-bar" aria-hidden="true"><span style={{ width: (total ? (value / total) * 100 : 0) + "%" }} /></span>
}

export function QuotaBar({ used, limit }) {
  if (limit == null) return <span className="quota"><span>{compact(used)} used</span><small>No daily limit</small></span>
  const ratio = limit ? used / limit : 1
  return <span className="quota">
    <span>{compact(used)} <small>/ {compact(limit)}</small></span>
    <span className={"quota-bar" + (ratio >= 0.9 ? " critical" : ratio >= 0.7 ? " warning" : "")} role="meter" aria-valuemin={0} aria-valuemax={limit} aria-valuenow={Math.min(used, limit)} aria-label="Daily tokens used">
      <span style={{ width: Math.min(ratio, 1) * 100 + "%" }} />
    </span>
  </span>
}
