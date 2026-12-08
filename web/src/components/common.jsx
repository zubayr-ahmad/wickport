import { useEffect, useState } from "react"
import { ArrowLeft, ArrowRight, CircleAlert, LoaderCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { admin } from "@/lib/api"

const numbers = new Intl.NumberFormat("en")
const utc = new Intl.DateTimeFormat("en", {
  month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", timeZone: "UTC",
})

export function count(value) {
  return value == null ? "—" : numbers.format(value)
}

export function time(value) {
  return value ? utc.format(new Date(value)) : "—"
}

export function useRows(path) {
  const [refreshKey, refresh] = useState(0)
  const [state, setState] = useState({ rows: [], error: "", loading: true })
  useEffect(() => {
    const controller = new AbortController()
    setState({ rows: [], error: "", loading: true })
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

export function PageTitle({ title, description, action }) {
  return <div className="page-title"><div><h1>{title}</h1><p>{description}</p></div>{action}</div>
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

export function Table({ data, columns, rowKey = (row) => row.id, empty }) {
  if (data.error) return <div className="empty"><Notice>{data.error}</Notice><Button variant="outline" onClick={data.reload}>Try again</Button></div>
  if (data.loading) return <div className="empty" role="status"><LoaderCircle className="animate-spin" size={20} />Loading…</div>
  if (!data.rows.length) return <div className="empty">{empty}</div>
  return <div className="table-scroll"><table><thead><tr>
    {columns.map(([heading, , align]) => <th key={heading} className={align} scope="col">{heading}</th>)}
  </tr></thead><tbody>{data.rows.map((row) => <tr key={rowKey(row)}>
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

export function Field({ label, name, hint, children, ...props }) {
  return <label className="form-field">
    <span>{label}</span>
    {children || <Input name={name} {...props} />}
    {hint && <small>{hint}</small>}
  </label>
}

export function SaveForm({ action, onSuccess, onCancel, children, submit = "Save changes", variant }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  async function save(event) {
    event.preventDefault()
    setError("")
    setBusy(true)
    try {
      onSuccess(await action(new FormData(event.currentTarget)))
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
      <Button type="submit" variant={variant} disabled={busy} aria-busy={busy}>{busy && <LoaderCircle className="animate-spin" />}{submit}</Button>
    </div>
  </form>
}

export function capitalized(value) {
  return value ? value[0].toUpperCase() + value.slice(1) : "—"
}
