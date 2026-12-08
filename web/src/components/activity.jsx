import { useState } from "react"
import {
  Activity, ArrowRight, Blocks, CircleCheck, Cpu, FileInput, FileOutput, KeyRound, OctagonX, RefreshCw, ScrollText,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import { Sheet } from "@/components/ui/sheet"
import { ToggleGroup } from "@/components/ui/toggle-group"
import { admin } from "@/lib/api"
import { BarChart, Legend, ShareBar } from "./charts"
import {
  CopyButton, Empty, Field, Metric, Notice, PageTitle, Pager, SaveForm, Status, Table, Time, capitalized, compact, count, time, useRows,
} from "./common"

const PAGE_SIZE = 25
const STATUSES = ["completed", "failed", "reserved", "unknown"]
const shortDay = new Intl.DateTimeFormat("en", { month: "short", day: "numeric", timeZone: "UTC" })
const weekday = new Intl.DateTimeFormat("en", { weekday: "short", timeZone: "UTC" })
const longDay = new Intl.DateTimeFormat("en", { weekday: "long", month: "short", day: "numeric", timeZone: "UTC" })
const requestSeries = [{ key: "completed", label: "Succeeded" }, { key: "failed", label: "Failed" }]
const tokenSeries = [{ key: "input", label: "Input tokens" }, { key: "output", label: "Output tokens" }]

function duration(milliseconds) {
  if (milliseconds == null) return "—"
  return milliseconds < 1000 ? milliseconds + " ms" : (milliseconds / 1000).toFixed(1) + " s"
}

function percent(part, total) {
  return total ? (part / total * 100).toFixed(1).replace(/\.0$/, "") + "%" : "—"
}

function change(current, previous) {
  return previous ? current / previous - 1 : undefined
}

function sum(days, field) {
  return days.reduce((total, day) => total + day[field], 0)
}

function dayColumns(days, values) {
  return days.map((day) => {
    const date = new Date(day.day)
    return { key: day.day, label: days.length > 7 ? shortDay.format(date) : weekday.format(date), title: longDay.format(date), values: values(day) }
  })
}

const requestColumn = ["Request", (row) => <div><strong>{row.model}</strong><small>{row.key_name}</small></div>]
const statusColumn = ["Status", (row) => <Status label={capitalized(row.status)} />]
const startedColumn = ["Started", (row) => <Time value={row.created_at} />]

function Breakdown({ title, description, data, by, empty, action }) {
  const total = data.rows.reduce((sum, row) => sum + row.input_tokens + row.output_tokens, 0)
  const columns = [
    [by, (row) => <div className="share"><strong>{row.name}</strong><ShareBar value={row.input_tokens + row.output_tokens} total={total} /></div>],
    ["Requests", (row) => count(row.requests), "numeric"],
    ["Tokens", (row) => compact(row.input_tokens + row.output_tokens), "numeric"],
    ["Share", (row) => percent(row.input_tokens + row.output_tokens, total), "numeric"],
  ]
  return <section className="panel">
    <div className="panel-heading"><div><h2>{title}</h2><p>{description}</p></div>{action}</div>
    <Table data={data} columns={columns} empty={empty} />
  </section>
}

export function Overview({ navigate }) {
  const [days, setDays] = useState("7")
  const overview = useRows("/overview")
  const activity = useRows("/activity?days=" + days)
  const recent = useRows("/requests?limit=6")
  const models = useRows("/breakdown?by=model&limit=5&days=" + days)
  const keys = useRows("/breakdown?by=key&limit=5&days=" + days)
  const summary = overview.rows
  const [yesterday = {}, today = {}] = activity.rows.slice(-2)
  const tokens = (day) => (day.input_tokens ?? 0) + (day.output_tokens ?? 0)
  const loading = activity.loading && !activity.rows.length
  const columns = [requestColumn, statusColumn, ["Tokens", (row) => row.input_tokens == null ? "—" : count(row.input_tokens + row.output_tokens), "numeric"], startedColumn]
  return <>
    <PageTitle title="Overview" description="Gateway traffic, reliability, and the keys and models that drive it." action={<div className="row-actions">
      <ToggleGroup label="Time range" value={days} onChange={setDays} options={[["7", "7 days"], ["30", "30 days"]]} />
      <Button variant="outline" size="icon" aria-label="Refresh" onClick={() => [overview, activity, recent, models, keys].forEach((data) => data.reload())}><RefreshCw /></Button>
    </div>} />
    <Notice>{overview.error || activity.error}</Notice>
    <section className="metrics" aria-label="Today">
      <Metric label="Requests today" icon={Activity} value={loading ? "…" : count(today.requests)} change={change(today.requests, yesterday.requests)} detail="vs yesterday" />
      <Metric label="Tokens today" icon={Blocks} value={loading ? "…" : compact(tokens(today))} change={change(tokens(today), tokens(yesterday))} detail="vs yesterday" />
      <Metric label="Success rate today" icon={CircleCheck} value={loading ? "…" : percent(today.requests - today.failed, today.requests)} detail={count(today.failed) + " failed"} />
      <Metric label="Active keys" icon={KeyRound} value={overview.loading ? "…" : count(summary.active_keys)} detail={count(summary.active_models) + " models available"} />
    </section>
    <div className="dashboard-grid">
      <section className="panel chart-panel">
        <div className="panel-heading"><div><h2>Requests</h2><p>{count(sum(activity.rows, "requests"))} in the last {days} days</p></div><Legend series={requestSeries} /></div>
        {loading ? <div className="chart-placeholder skeleton" /> : <BarChart label="Requests per UTC day" series={requestSeries}
          columns={dayColumns(activity.rows, (day) => ({ completed: day.requests - day.failed, failed: day.failed }))} />}
      </section>
      <Breakdown title="Top models" description={"By tokens, last " + days + " days"} data={models} by="Model"
        empty={<Empty icon={Cpu} title="No model traffic">Requests will appear here once clients use a model.</Empty>} />
      <section className="panel">
        <div className="panel-heading"><div><h2>Recent requests</h2><p>Latest calls through the gateway</p></div><Button variant="ghost" size="sm" onClick={() => navigate("requests")}>View all <ArrowRight /></Button></div>
        <Table data={recent} columns={columns} empty={<Empty icon={ScrollText} title="No requests yet">Send a request with an API key to see it here.</Empty>} />
      </section>
      <Breakdown title="Top keys" description={"By tokens, last " + days + " days"} data={keys} by="Key"
        empty={<Empty icon={KeyRound} title="No key activity">Keys appear here after their first request.</Empty>} />
    </div>
  </>
}

export function Usage() {
  const [days, setDays] = useState("30")
  const span = Number(days)
  const activity = useRows("/activity?days=" + span * 2)
  const models = useRows("/breakdown?by=model&limit=10&days=" + days)
  const keys = useRows("/breakdown?by=key&limit=10&days=" + days)
  const previous = activity.rows.slice(0, span)
  const current = activity.rows.slice(span)
  const loading = activity.loading && !activity.rows.length
  const metric = (field, format = compact) => ({ value: loading ? "…" : format(sum(current, field)), change: change(sum(current, field), sum(previous, field)) })
  return <>
    <PageTitle title="Token usage" description="Token consumption over time, by model and by key." action={
      <ToggleGroup label="Time range" value={days} onChange={setDays} options={[["7", "7 days"], ["30", "30 days"], ["90", "90 days"]]} />} />
    <Notice>{activity.error}</Notice>
    <section className="metrics" aria-label={"Last " + days + " days"}>
      <Metric label="Requests" icon={Activity} {...metric("requests", count)} detail={"vs previous " + days + " days"} />
      <Metric label="Input tokens" icon={FileInput} {...metric("input_tokens")} detail={"vs previous " + days + " days"} />
      <Metric label="Output tokens" icon={FileOutput} {...metric("output_tokens")} detail={"vs previous " + days + " days"} />
      <Metric label="Failure rate" icon={OctagonX} value={loading ? "…" : percent(sum(current, "failed"), sum(current, "requests"))} detail={count(sum(current, "failed")) + " failed requests"} />
    </section>
    <section className="panel chart-panel">
      <div className="panel-heading"><div><h2>Tokens per day</h2><p>Input and output tokens for completed requests, UTC days</p></div><Legend series={tokenSeries} /></div>
      {loading ? <div className="chart-placeholder skeleton" /> : <BarChart label="Tokens per UTC day" series={tokenSeries}
        columns={dayColumns(current, (day) => ({ input: day.input_tokens, output: day.output_tokens }))} />}
    </section>
    <div className="split-grid">
      <Breakdown title="By model" description={"Last " + days + " days"} data={models} by="Model"
        empty={<Empty icon={Cpu} title="No model usage">Nothing was recorded in this period.</Empty>} />
      <Breakdown title="By key" description={"Last " + days + " days"} data={keys} by="Key"
        empty={<Empty icon={KeyRound} title="No key usage">Nothing was recorded in this period.</Empty>} />
    </div>
  </>
}

function RequestDetails({ request, onClose, onReconciled }) {
  const details = [
    ["Status", <Status label={capitalized(request.status)} />],
    ["Model", request.model],
    ["API key", request.key_name],
    ["HTTP status", request.http_status ?? "—"],
    ["Error code", request.error_code ? <code>{request.error_code}</code> : "—"],
    ["Started", time(request.created_at) + " UTC"],
    ["Finished", request.finished_at ? time(request.finished_at) + " UTC" : "—"],
    ["Latency", duration(request.duration_ms)],
    ["Input tokens", count(request.input_tokens) + " of " + count(request.reserved_input_tokens) + " reserved"],
    ["Output tokens", count(request.output_tokens) + " of " + count(request.reserved_output_tokens) + " reserved"],
  ]
  return <Sheet title="Request details" description={request.model + " · " + request.key_name} onClose={onClose}>
    <div className="identifier"><code>{request.id}</code><CopyButton value={request.id} label="Copy request ID" /></div>
    <dl className="details">{details.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
    {request.status === "unknown" && <section className="sheet-section">
      <h3>Reconcile usage</h3>
      <p>The gateway lost track of this request’s token counts. Enter the actual totals from Ollama to settle the key’s quota.</p>
      <SaveForm submit="Record usage" success="Usage recorded" onSuccess={onReconciled}
        action={(form) => admin("/requests/" + request.id + "/reconcile", { method: "POST", body: {
          input_tokens: Number(form.get("input")), output_tokens: Number(form.get("output")),
        } })}>
        <div className="field-grid"><Field label="Input tokens" name="input" type="number" min={0} required /><Field label="Output tokens" name="output" type="number" min={0} required /></div>
      </SaveForm>
    </section>}
  </Sheet>
}

export function Requests({ filter, clearFilter }) {
  const [status, setStatus] = useState("all")
  const [model, setModel] = useState("all")
  const [page, setPage] = useState(0)
  const [selected, setSelected] = useState(null)
  const query = new URLSearchParams({ limit: PAGE_SIZE, offset: page * PAGE_SIZE })
  if (status !== "all") query.set("status", status)
  if (model !== "all") query.set("model", model)
  if (filter) query.set("key_id", filter.id)
  const data = useRows("/requests?" + query)
  const models = useRows("/models?limit=500")
  const columns = [
    requestColumn,
    statusColumn,
    ["Input", (row) => count(row.input_tokens), "numeric"],
    ["Output", (row) => count(row.output_tokens), "numeric"],
    ["Latency", (row) => duration(row.duration_ms), "numeric"],
    startedColumn,
  ]
  return <>
    <PageTitle title="Requests" description="Every inference call, with its outcome, latency, and token counts." />
    {filter && <div className="filter-row"><span>Showing requests from <strong>{filter.name}</strong></span><Button size="sm" variant="ghost" onClick={() => { setPage(0); clearFilter() }}>Show all keys</Button></div>}
    <section className="panel">
      <div className="panel-heading">
        <h2>Request history</h2>
        <div className="filters">
          <Select aria-label="Status" value={status} onValueChange={(value) => { setStatus(value); setPage(0) }}
            options={[["all", "All statuses"], ...STATUSES.map((value) => [value, capitalized(value)])]} />
          <Select aria-label="Model" value={model} onValueChange={(value) => { setModel(value); setPage(0) }}
            options={[["all", "All models"], ...models.rows.map((row) => [row.alias, row.alias])]} />
        </div>
      </div>
      <Table data={data} columns={columns} onRowClick={setSelected}
        empty={<Empty icon={ScrollText} title="No requests found">{status === "all" && model === "all" && !filter ? "Send a request with an API key to see it here." : "Try a different filter."}</Empty>} />
      <Pager page={page} setPage={setPage} size={PAGE_SIZE} rows={data.rows} />
    </section>
    {selected && <RequestDetails request={selected} onClose={() => setSelected(null)} onReconciled={() => { setSelected(null); data.reload() }} />}
  </>
}
