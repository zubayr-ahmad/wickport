import { useState } from "react"
import { Activity, ArrowRight, Blocks, Cpu, KeyRound, RefreshCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Modal } from "@/components/ui/dialog"
import { Select } from "@/components/ui/select"
import { admin } from "@/lib/api"
import { Field, Notice, PageTitle, Pager, SaveForm, Status, Table, capitalized, count, time, useRows } from "./common"

const PAGE_SIZE = 25
const weekday = new Intl.DateTimeFormat("en", { weekday: "short", timeZone: "UTC" })
const longDay = new Intl.DateTimeFormat("en", { weekday: "long", month: "short", day: "numeric", timeZone: "UTC" })

const requestColumn = ["Request", (row) => <div><strong>{row.model}</strong><small>{row.key_name} · <code>{row.id.slice(-8)}</code></small></div>]
const statusColumn = ["Status", (row) => <Status label={capitalized(row.status)} />]
const startedColumn = ["Started (UTC)", (row) => time(row.created_at)]

function RequestChart({ days }) {
  const max = Math.max(...days.map((day) => day.requests), 1)
  return <div className="chart">
    {days.map((day, index) => <div className={"chart-column" + (index === days.length - 1 ? " today" : "")} key={day.day}
      title={longDay.format(new Date(day.day)) + ": " + count(day.requests) + " requests, " + count(day.tokens) + " tokens"}>
      <span>{count(day.requests)}</span>
      <span className="chart-track" aria-hidden="true"><span className="chart-bar" style={{ height: (day.requests / max) * 100 + "%" }} /></span>
      <span>{weekday.format(new Date(day.day))}</span>
    </div>)}
  </div>
}

export function Overview({ navigate }) {
  const overview = useRows("/overview")
  const activity = useRows("/activity")
  const recent = useRows("/requests?limit=5")
  const summary = overview.rows
  const yesterday = activity.rows.at(-2)
  const weekTotal = activity.rows.reduce((total, day) => total + day.requests, 0)
  const metrics = [
    ["Requests today", summary.requests_today, Activity, yesterday && count(yesterday.requests) + " yesterday"],
    ["Tokens today", summary.tokens_today, Blocks, yesterday && count(yesterday.tokens) + " yesterday"],
    ["Active keys", summary.active_keys, KeyRound, "Across active users"],
    ["Available models", summary.active_models, Cpu, "Served to clients"],
  ]
  const columns = [
    requestColumn,
    statusColumn,
    ["Tokens", (row) => row.input_tokens == null ? "—" : count(row.input_tokens + row.output_tokens), "numeric"],
    startedColumn,
  ]
  return <>
    <PageTitle title="Overview" description="Review gateway usage, access, and recent requests." action={<Button variant="outline" onClick={() => { overview.reload(); activity.reload(); recent.reload() }}><RefreshCw /> Refresh</Button>} />
    <Notice>{overview.error}</Notice>
    <section className="metrics" aria-label="Gateway summary">{metrics.map(([label, value, Icon, detail]) =>
      <div className="metric" key={label}>
        <header><span>{label}</span><span className="icon-tile"><Icon size={16} /></span></header>
        <strong>{overview.loading ? "…" : count(value)}</strong>
        <small>{detail || " "}</small>
      </div>)}</section>
    <div className="overview-detail">
      <section className="panel chart-panel">
        <div className="panel-heading">
          <div><h2>Request activity</h2><p>Requests per UTC day</p></div>
          {!activity.loading && !activity.error && <span><strong>{count(weekTotal)}</strong> this week</span>}
        </div>
        {activity.loading ? <div className="empty" role="status">Loading activity…</div>
          : activity.error ? <div className="empty"><Notice>{activity.error}</Notice></div>
            : <RequestChart days={activity.rows} />}
      </section>
      <section className="panel">
        <div className="panel-heading"><div><h2>Recent requests</h2><p>Latest inference calls</p></div><Button variant="ghost" size="sm" onClick={() => navigate("requests")}>View all <ArrowRight /></Button></div>
        <Table data={recent} columns={columns} empty="Send a request with an API key to see it here." />
      </section>
    </div>
  </>
}

export function Usage() {
  const [today, setToday] = useState(true)
  const [page, setPage] = useState(0)
  const data = useRows("/usage?limit=" + PAGE_SIZE + "&offset=" + page * PAGE_SIZE + "&today=" + today)
  const columns = [
    ["Key", (row) => <strong>{row.key_name}</strong>],
    ["Model", (row) => row.model],
    statusColumn,
    ["Requests", (row) => count(row.requests), "numeric"],
    ["Input tokens", (row) => count(row.input_tokens), "numeric"],
    ["Output tokens", (row) => count(row.output_tokens), "numeric"],
  ]
  return <>
    <PageTitle title="Token usage" description="Review request and token totals grouped by key, model, and status." />
    <section className="panel">
      <div className="panel-heading"><h2>Usage by key</h2><label className="filter-control"><span>Period</span><Select value={String(today)} onChange={(event) => { setToday(event.target.value === "true"); setPage(0) }}><option value="true">Today (UTC)</option><option value="false">All time</option></Select></label></div>
      <Table data={data} columns={columns} rowKey={(row) => [row.key_id, row.model, row.status].join("/")} empty="There is no usage recorded for this period." />
      <Pager page={page} setPage={setPage} size={PAGE_SIZE} rows={data.rows} />
    </section>
  </>
}

export function Requests() {
  const [status, setStatus] = useState("")
  const [page, setPage] = useState(0)
  const [selected, setSelected] = useState(null)
  const data = useRows("/requests?limit=" + PAGE_SIZE + "&offset=" + page * PAGE_SIZE + (status ? "&status=" + status : ""))
  const close = () => setSelected(null)
  const columns = [
    requestColumn,
    statusColumn,
    ["Input tokens", (row) => count(row.input_tokens), "numeric"],
    ["Output tokens", (row) => count(row.output_tokens), "numeric"],
    startedColumn,
    ["Actions", (row) => row.status === "unknown" && <Button size="sm" variant="outline" onClick={() => setSelected(row)}>Reconcile</Button>, "actions"],
  ]
  return <>
    <PageTitle title="Requests" description="Inspect inference activity and reconcile requests with unknown usage." />
    <section className="panel">
      <div className="panel-heading"><h2>Request history</h2><label className="filter-control"><span>Status</span><Select value={status} onChange={(event) => { setStatus(event.target.value); setPage(0) }}><option value="">All statuses</option>{["completed", "failed", "reserved", "unknown"].map((value) => <option key={value} value={value}>{capitalized(value)}</option>)}</Select></label></div>
      <Table data={data} columns={columns} empty="No requests match this filter." />
      <Pager page={page} setPage={setPage} size={PAGE_SIZE} rows={data.rows} />
    </section>
    {selected && <Modal title="Reconcile request" description={"Enter the actual token counts for this " + selected.model + " request from " + selected.key_name + "."} onClose={close}>
      <SaveForm onSuccess={() => { close(); data.reload() }} onCancel={close} submit="Record usage"
        action={(form) => admin("/requests/" + selected.id + "/reconcile", { method: "POST", body: {
          input_tokens: Number(form.get("input")), output_tokens: Number(form.get("output")),
        } })}>
        <div className="field-grid"><Field label="Input tokens" name="input" type="number" min={0} required /><Field label="Output tokens" name="output" type="number" min={0} required /></div>
      </SaveForm>
    </Modal>}
  </>
}
