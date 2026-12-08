import { createContext, useContext, useEffect, useState } from "react"
import { createPortal } from "react-dom"
import { ArrowLeft, ArrowRight, Check, CircleAlert, Copy, TrendingDown, TrendingUp } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { toast } from "@/components/ui/toast"
import { Tooltip } from "@/components/ui/tooltip"
import { admin } from "@/lib/api"

const numbers = new Intl.NumberFormat("en")
const compactNumbers = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 })
const relative = new Intl.RelativeTimeFormat("en", { numeric: "auto" })
const utc = new Intl.DateTimeFormat("en", {
  month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC",
})
const units = [["day", 86400], ["hour", 3600], ["minute", 60]]

export function count(value) {
  return value == null ? "—" : numbers.format(value)
}

export function compact(value) {
  return value == null ? "—" : compactNumbers.format(value)
}

export function time(value) {
  return value ? utc.format(new Date(value)) : "—"
}

export function ago(value) {
  const seconds = (Date.parse(value) - Date.now()) / 1000
  if (Math.abs(seconds) < 45) return "just now"
  if (Math.abs(seconds) > 7 * 86400) return time(value)
  const [unit, size] = units.find(([, size]) => Math.abs(seconds) >= size) || ["second", 1]
  return relative.format(Math.round(seconds / size), unit)
}

export function Time({ value, empty = "—" }) {
  return value ? <time dateTime={value} title={time(value) + " UTC"}>{ago(value)}</time> : empty
}

export function useRows(path) {
  const [refreshKey, refresh] = useState(0)
  const [state, setState] = useState({ rows: [], error: "", loading: true })
  useEffect(() => {
    const controller = new AbortController()
    setState((current) => ({ ...current, error: "", loading: true }))
    admin(path, { signal: controller.signal }).then(
      (rows) => setState({ rows, error: "", loading: false }),
      (error) => {
        if (!controller.signal.aborted) setState({ rows: [], error: error.message, loading: false })
      },
    )
    return () => controller.abort()
  }, [path, refreshKey])
  return { ...state, reload: () => refresh((value) => value + 1) }
}

export const PageHeader = createContext(null)

export function PageTitle({ title, description, action }) {
  const header = useContext(PageHeader)
  return header && createPortal(<><div className="page-title"><h1>{title}</h1><p>{description}</p></div>{action}</>, header)
}

export function Notice({ children }) {
  return children && <div className="notice" role="alert"><CircleAlert size={16} /><span>{children}</span></div>
}

export function Status({ label }) {
  const style = ["Active", "Completed"].includes(label) ? "positive"
    : ["Failed", "Revoked", "Expired"].includes(label) ? "negative"
      : label === "Unknown" ? "warning" : "neutral"
  return <span className={"status " + style}><i />{label}</span>
}

export function Empty({ icon: Icon, title, children, action }) {
  return <div className="empty">
    {Icon && <span className="empty-icon"><Icon size={20} /></span>}
    <div><strong>{title}</strong>{children && <p>{children}</p>}</div>
    {action}
  </div>
}

export function Metric({ label, value, icon: Icon, detail, change }) {
  const Trend = change > 0 ? TrendingUp : TrendingDown
  return <div className="metric">
    <header><span>{label}</span><span className="icon-tile"><Icon size={16} /></span></header>
    <strong>{value}</strong>
    <small>
      {Number.isFinite(change) && change !== 0 && <span className={"trend " + (change > 0 ? "up" : "down")}><Trend size={12} />{Math.abs(Math.round(change * 100))}%</span>}
      {detail}
    </small>
  </div>
}

export function Table({ data, columns, rowKey = (row) => row.id, empty, onRowClick }) {
  if (data.error) return <div className="empty"><Notice>{data.error}</Notice><Button variant="outline" onClick={data.reload}>Try again</Button></div>
  if (!data.loading && !data.rows.length) return empty
  const rows = data.loading && !data.rows.length ? [...Array(5).keys()] : data.rows
  return <div className="table-scroll" aria-busy={data.loading}><table><thead><tr>
    {columns.map(([heading, , align]) => <th key={heading} className={align} scope="col">{heading}</th>)}
  </tr></thead><tbody>{rows.map((row) => typeof row === "number"
    ? <tr key={row} className="skeleton-row">{columns.map(([heading, , align]) => <td key={heading} className={align}><span className="skeleton" /></td>)}</tr>
    : <tr key={rowKey(row)} className={onRowClick && "clickable"} tabIndex={onRowClick ? 0 : undefined}
      onClick={onRowClick && ((event) => !event.target.closest("button, a") && onRowClick(row))}
      onKeyDown={onRowClick && ((event) => event.key === "Enter" && event.target === event.currentTarget && onRowClick(row))}>
      {columns.map(([heading, cell, align]) => <td key={heading} className={align}>{cell(row)}</td>)}
    </tr>)}</tbody></table></div>
}

export function Pager({ page, setPage, rows, size }) {
  if (!page && rows.length < size) return null
  return <div className="pager">
    <span>Page {page + 1}</span>
    <div className="row-actions">
      <Button size="icon-sm" variant="outline" aria-label="Previous page" disabled={!page} onClick={() => setPage(page - 1)}><ArrowLeft /></Button>
      <Button size="icon-sm" variant="outline" aria-label="Next page" disabled={rows.length < size} onClick={() => setPage(page + 1)}><ArrowRight /></Button>
    </div>
  </div>
}

export function CopyButton({ value, label = "Copy" }) {
  const [copied, setCopied] = useState(false)
  useEffect(() => {
    if (!copied) return
    const timer = setTimeout(() => setCopied(false), 1600)
    return () => clearTimeout(timer)
  }, [copied])
  return <Tooltip label={copied ? "Copied" : label}>
    <Button variant="ghost" size="icon-sm" aria-label={copied ? "Copied" : label} onClick={async () => {
      try {
        await navigator.clipboard.writeText(value)
        setCopied(true)
      } catch {
        toast("The browser blocked clipboard access.", "error")
      }
    }}>{copied ? <Check /> : <Copy />}</Button>
  </Tooltip>
}

export function Field({ label, name, hint, children, ...props }) {
  return <label className="form-field">
    <span>{label}</span>
    {children || <Input name={name} {...props} />}
    {hint && <small>{hint}</small>}
  </label>
}

export function SaveForm({ action, onSuccess, onCancel, children, submit = "Save changes", success, variant }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function save(event) {
    event.preventDefault()
    setError("")
    setBusy(true)
    try {
      const result = await action(new FormData(event.currentTarget))
      if (success) toast(success)
      onSuccess(result)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }
  return <form className="form-stack" onSubmit={save}>
    {children}
    <Notice>{error}</Notice>
    <div className="form-actions">
      {onCancel && <Button variant="outline" disabled={busy} onClick={onCancel}>Cancel</Button>}
      <Button type="submit" variant={variant} disabled={busy} aria-busy={busy}>{busy && <span className="spinner" aria-hidden="true" />}{submit}</Button>
    </div>
  </form>
}

export function capitalized(value) {
  return value ? value[0].toUpperCase() + value.slice(1) : "—"
}
