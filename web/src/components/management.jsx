import { useState } from "react"
import { Ban, Cpu, KeyRound, Pencil, Plus, Power, PowerOff, ScrollText, TriangleAlert, UserCheck, UserX, UsersRound } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Combobox } from "@/components/ui/combobox"
import { Modal } from "@/components/ui/dialog"
import { Menu } from "@/components/ui/menu"
import { Switch } from "@/components/ui/switch"
import { toast } from "@/components/ui/toast"
import { ToggleGroup } from "@/components/ui/toggle-group"
import { admin } from "@/lib/api"
import { QuotaBar } from "./charts"
import { CopyButton, Empty, Field, PageTitle, Pager, SaveForm, Status, Table, Time, count, useRows } from "./common"

const pageSize = 25
const range = (page) => "limit=" + pageSize + "&offset=" + page * pageSize
const body = (method, data) => ({ method, body: data })
const id = (value) => encodeURIComponent(value)
const modelDefaults = {
  max_context_tokens: 2048, max_output_tokens: 512,
  default_context_tokens: 2048, default_output_tokens: 512, default_temperature: 0.7,
}
const modelFields = [
  ["Request limits", "The most a client may ask for in one request.", [
    ["max_context_tokens", "Context limit"], ["max_output_tokens", "Output limit"],
  ]],
  ["Defaults", "Used when a request does not set its own options.", [
    ["default_context_tokens", "Context"], ["default_output_tokens", "Output"], ["default_temperature", "Temperature"],
  ]],
]

function initials(name) {
  return name.split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase()
}

async function attempt(action, success) {
  try {
    await action()
    toast(success)
  } catch (failure) {
    toast(failure.message, "error")
  }
}

function modelBody(model, changes) {
  return { ...Object.fromEntries(["alias", "ollama_tag", ...Object.keys(modelDefaults)].map((key) => [key, model[key]])), ...changes }
}

export function Models() {
  const [page, setPage] = useState(0)
  const [editing, setEditing] = useState(null)
  const data = useRows("/models?" + range(page))
  const close = () => setEditing(null)
  const toggle = (row) => attempt(async () => {
    await admin("/models", body("PUT", modelBody(row, { is_active: !row.is_active })))
    data.reload()
  }, row.alias + (row.is_active ? " disabled" : " enabled"))
  const columns = [
    ["Model", (row) => <div><strong>{row.alias}</strong><small>{row.ollama_tag}</small></div>],
    ["Status", (row) => <Status label={row.is_active ? "Active" : "Disabled"} />],
    ["Requests today", (row) => count(row.requests_today), "numeric"],
    ["Context limit", (row) => count(row.max_context_tokens), "numeric"],
    ["Output limit", (row) => count(row.max_output_tokens), "numeric"],
    ["Temperature", (row) => row.default_temperature, "numeric"],
    ["", (row) => <Menu label={"Actions for " + row.alias} items={[
      { label: "Edit model", icon: Pencil, onSelect: () => setEditing(row) },
      row.is_active
        ? { label: "Disable", icon: PowerOff, onSelect: () => toggle(row), destructive: true }
        : { label: "Enable", icon: Power, onSelect: () => toggle(row) },
    ]} />, "actions"],
  ]
  return <>
    <PageTitle title="Models" description="Ollama models clients can call, with their limits and defaults." action={<Button onClick={() => setEditing({})}><Plus /> Add model</Button>} />
    <section className="panel">
      <Table data={data} columns={columns} rowKey={(row) => row.alias}
        empty={<Empty icon={Cpu} title="No models registered" action={<Button variant="outline" onClick={() => setEditing({})}><Plus /> Add model</Button>}>Register a model that is already installed in Ollama.</Empty>} />
      <Pager page={page} setPage={setPage} rows={data.rows} size={pageSize} />
    </section>
    {editing && <Modal title={editing.alias ? "Edit " + editing.alias : "Add model"} description="The Ollama tag must already be pulled on your Ollama server." onClose={close}>
      <SaveForm submit={editing.alias ? "Save model" : "Add model"} success={editing.alias ? "Model saved" : "Model added"} onSuccess={() => { close(); data.reload() }} onCancel={close}
        action={(form) => admin("/models", body("PUT", {
          alias: form.get("alias"),
          ollama_tag: form.get("ollama_tag"),
          is_active: form.has("is_active"),
          ...Object.fromEntries(Object.keys(modelDefaults).map((key) => [key, Number(form.get(key))])),
        }))}>
        <div className="field-grid">
          <Field label="Alias" name="alias" hint={editing.alias ? "Aliases cannot change." : "The name clients request."} defaultValue={editing.alias} readOnly={!!editing.alias} required maxLength={100} autoFocus={!editing.alias} />
          <Field label="Ollama tag" name="ollama_tag" hint="As shown by ollama list." defaultValue={editing.ollama_tag} placeholder="llama3.2:latest" required maxLength={200} />
        </div>
        {modelFields.map(([title, hint, fields]) => <fieldset className="form-section" key={title}>
          <legend>{title}</legend><p>{hint}</p>
          <div className={"field-grid" + (fields.length > 2 ? " thirds" : "")}>
            {fields.map(([key, label]) => <Field key={key} name={key} label={label} type="number"
              min={key === "default_temperature" ? 0 : 1} max={key === "default_temperature" ? 2 : 131072}
              step={key === "default_temperature" ? "0.1" : "1"}
              defaultValue={editing[key] ?? modelDefaults[key]} required />)}
          </div>
        </fieldset>)}
        <Switch name="is_active" label="Available to clients" defaultChecked={editing.is_active !== false} />
      </SaveForm>
    </Modal>}
  </>
}

export function Users({ onKeys }) {
  const [page, setPage] = useState(0)
  const [dialog, setDialog] = useState(null)
  const data = useRows("/users?" + range(page))
  const close = () => setDialog(null)
  const activate = (row) => attempt(async () => {
    await admin("/users/" + id(row.id), body("PATCH", { active: true }))
    data.reload()
  }, row.name + " can use the gateway again")
  const columns = [
    ["User", (row) => <div className="cell-identity"><span className="avatar" aria-hidden="true">{initials(row.name)}</span><div><strong>{row.name}</strong><small>{row.email || "No email"}</small></div></div>],
    ["Status", (row) => <Status label={row.is_active ? "Active" : "Inactive"} />],
    ["Active keys", (row) => count(row.active_keys), "numeric"],
    ["Last active", (row) => <Time value={row.last_used_at} empty="Never" />],
    ["Added", (row) => <Time value={row.created_at} />],
    ["", (row) => <Menu label={"Actions for " + row.name} items={[
      { label: "View keys", icon: KeyRound, onSelect: () => onKeys(row) },
      row.is_active
        ? { label: "Deactivate", icon: UserX, onSelect: () => setDialog({ type: "deactivate", user: row }), destructive: true }
        : { label: "Activate", icon: UserCheck, onSelect: () => activate(row) },
    ]} />, "actions"],
  ]
  return <>
    <PageTitle title="Users" description="The people and services that hold API keys." action={<Button onClick={() => setDialog({ type: "create" })}><Plus /> Add user</Button>} />
    <section className="panel">
      <Table data={data} columns={columns}
        empty={<Empty icon={UsersRound} title="No users yet" action={<Button variant="outline" onClick={() => setDialog({ type: "create" })}><Plus /> Add user</Button>}>Add a user, then issue them an API key.</Empty>} />
      <Pager page={page} setPage={setPage} rows={data.rows} size={pageSize} />
    </section>
    {dialog?.type === "create" && <Modal title="Add user" description="Users authenticate with the API keys you issue to them." onClose={close}>
      <SaveForm submit="Add user" success="User added" onSuccess={() => { close(); data.reload() }} onCancel={close}
        action={(form) => admin("/users", body("POST", { name: form.get("name"), email: form.get("email") }))}>
        <Field label="Name" name="name" placeholder="Analytics service" required maxLength={120} autoFocus />
        <Field label="Email" name="email" type="email" hint="Optional. Must be unique." maxLength={254} />
      </SaveForm>
    </Modal>}
    {dialog?.type === "deactivate" && <Modal title={"Deactivate " + dialog.user.name + "?"} description={"Their " + count(dialog.user.active_keys) + " active keys stop working until you activate the user again. Keys are kept."} onClose={close}>
      <SaveForm submit="Deactivate" variant="destructive" success={dialog.user.name + " deactivated"} onSuccess={() => { close(); data.reload() }} onCancel={close}
        action={() => admin("/users/" + id(dialog.user.id), body("PATCH", { active: false }))} />
    </Modal>}
  </>
}

function keyStatus(key) {
  if (key.revoked_at) return "Revoked"
  if (key.expires_at && Date.parse(key.expires_at) <= Date.now()) return "Expired"
  return "Active"
}

function dailyQuota(key) {
  const used = [key.input_tokens_today, key.output_tokens_today, key.input_tokens_today + key.output_tokens_today]
  const limits = [key.input_token_limit, key.output_token_limit, key.total_token_limit]
  const binding = limits.map((limit, index) => ({ used: used[index], limit }))
    .filter(({ limit }) => limit != null)
    .sort((first, second) => second.used / (second.limit || 1) - first.used / (first.limit || 1))[0]
  return binding || { used: used[2], limit: null }
}

function keyChanges(form) {
  const readLimit = (field) => form.get(field) === "" ? null : Number(form.get(field))
  const expiration = form.get("expires_at")
  return {
    name: form.get("name"),
    requests_per_minute: Number(form.get("requests_per_minute")),
    input_token_limit: readLimit("input_token_limit"),
    output_token_limit: readLimit("output_token_limit"),
    total_token_limit: readLimit("total_token_limit"),
    expires_at: expiration ? expiration + ":00Z" : null,
  }
}

function KeyValue({ value, onDone }) {
  return <>
    <div className="secret-value"><code>{value}</code><CopyButton value={value} label="Copy API key" /></div>
    <p className="caution"><TriangleAlert size={16} aria-hidden="true" />Store it somewhere safe. Wickport keeps only a hash, so it cannot show this key again.</p>
    <div className="form-actions"><Button onClick={onDone}>Done</Button></div>
  </>
}

export function Keys({ filter, clearFilter, navigate }) {
  const [page, setPage] = useState(0)
  const [status, setStatus] = useState("all")
  const [dialog, setDialog] = useState(null)
  const query = new URLSearchParams({ limit: pageSize, offset: page * pageSize })
  if (filter) query.set("user_id", filter.id)
  if (status !== "all") query.set("status", status)
  const data = useRows("/keys?" + query)
  const people = useRows("/users?limit=500")
  const close = () => setDialog(null)
  const key = dialog?.key
  const owners = filter && !people.rows.some((person) => person.id === filter.id) ? [filter, ...people.rows] : people.rows
  const columns = [
    ["Name", (row) => <strong>{row.name}</strong>],
    ["Key", (row) => <code className="key-prefix">{row.key_prefix}…</code>],
    ["Owner", (row) => people.rows.find((person) => person.id === row.user_id)?.name || "—"],
    ["Status", (row) => <Status label={keyStatus(row)} />],
    ["Tokens today", (row) => keyStatus(row) === "Active" ? <QuotaBar {...dailyQuota(row)} /> : "—"],
    ["Last used", (row) => <Time value={row.last_used_at} empty="Never" />],
    ["Expires", (row) => <Time value={row.expires_at} empty="Never" />],
    ["", (row) => <Menu label={"Actions for " + row.name} items={[
      !row.revoked_at && { label: "Edit key", icon: Pencil, onSelect: () => setDialog({ type: "edit", key: row }) },
      { label: "View requests", icon: ScrollText, onSelect: () => navigate("requests", { id: row.id, name: row.name }) },
      !row.revoked_at && { label: "Revoke", icon: Ban, onSelect: () => setDialog({ type: "revoke", key: row }), destructive: true },
    ]} />, "actions"],
  ]
  return <>
    <PageTitle title="API keys" description="Client credentials with their own rate limits and daily token budgets." action={<Button onClick={() => setDialog({ type: "create" })}><Plus /> Create key</Button>} />
    {filter && <div className="filter-row"><span>Showing keys for <strong>{filter.name}</strong></span><Button size="sm" variant="ghost" onClick={() => { setPage(0); clearFilter() }}>Show all users</Button></div>}
    <section className="panel">
      <div className="panel-heading">
        <ToggleGroup label="Key status" value={status} onChange={(value) => { setStatus(value); setPage(0) }}
          options={[["all", "All"], ["active", "Active"], ["expired", "Expired"], ["revoked", "Revoked"]]} />
        <span>Budgets reset at 00:00 UTC</span>
      </div>
      <Table data={data} columns={columns}
        empty={<Empty icon={KeyRound} title={status === "all" ? "No API keys yet" : "No " + status + " keys"}
          action={status === "all" && <Button variant="outline" onClick={() => setDialog({ type: "create" })}><Plus /> Create key</Button>}>
          {status === "all" ? "Create a key to give a user access to the gateway." : "Keys with this status will appear here."}</Empty>} />
      <Pager page={page} setPage={setPage} rows={data.rows} size={pageSize} />
    </section>
    {dialog?.type === "reveal" && <Modal title="Copy your new API key" description="This is the only time the full key is shown." onClose={close}><KeyValue value={dialog.value} onDone={close} /></Modal>}
    {dialog?.type === "revoke" && <Modal title={"Revoke " + key.name + "?"} description="Clients using this key lose access immediately. This cannot be undone." onClose={close}>
      <SaveForm submit="Revoke key" variant="destructive" success={key.name + " revoked"} onSuccess={() => { close(); data.reload() }} onCancel={close}
        action={() => admin("/keys/" + id(key.id), { method: "DELETE" })} />
    </Modal>}
    {["create", "edit"].includes(dialog?.type) && <Modal title={key ? "Edit " + key.name : "Create API key"} description={key ? "Changes apply from the next request." : "Issue a key to a user and set its limits."} onClose={close}>
      <SaveForm submit={key ? "Save changes" : "Create key"} success={key && "Key updated"} onCancel={close} onSuccess={(result) => {
        data.reload()
        setDialog(result ? { type: "reveal", value: result.api_key } : null)
      }} action={(form) => key
        ? admin("/keys/" + id(key.id), body("PATCH", keyChanges(form)))
        : admin("/keys", body("POST", { ...keyChanges(form), user_id: form.get("user_id") }))}>
        {!key && <Field label="Owner" hint={!people.loading && !people.rows.length ? "Add a user before creating a key." : people.error}>
          <Combobox name="user_id" defaultValue={filter?.id || ""} placeholder="Select a user" searchPlaceholder="Search users…" empty="No users match." required
            options={owners.map((person) => ({ value: person.id, label: person.name, hint: person.email }))} />
        </Field>}
        <Field label="Key name" name="name" defaultValue={key?.name} placeholder="Production backend" required maxLength={120} />
        <fieldset className="form-section">
          <legend>Limits</legend><p>Daily budgets reset at 00:00 UTC. Leave a budget empty for no limit.</p>
          <div className="field-grid">
            <Field label="Requests per minute" name="requests_per_minute" type="number" min={1} defaultValue={key?.requests_per_minute ?? 10} required />
            <Field label="Daily total tokens" name="total_token_limit" type="number" min={0} placeholder="No limit" defaultValue={key?.total_token_limit ?? ""} />
            <Field label="Daily input tokens" name="input_token_limit" type="number" min={0} placeholder="No limit" defaultValue={key ? key.input_token_limit ?? "" : 10000} />
            <Field label="Daily output tokens" name="output_token_limit" type="number" min={0} placeholder="No limit" defaultValue={key ? key.output_token_limit ?? "" : 10000} />
          </div>
        </fieldset>
        <Field label="Expires (UTC)" name="expires_at" type="datetime-local" hint="Optional. The key stops working at this time." defaultValue={key?.expires_at?.slice(0, 16)} />
      </SaveForm>
    </Modal>}
  </>
}
