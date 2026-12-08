import { useState } from "react"
import { Check, Copy, Pencil, Plus } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Modal } from "@/components/ui/dialog"
import { Select } from "@/components/ui/select"
import { admin } from "@/lib/api"
import { Field, PageTitle, Pager, SaveForm, Status, Table, count, time, useRows } from "./common"

const pageSize = 25
const range = (page) => "limit=" + pageSize + "&offset=" + page * pageSize
const body = (method, data) => ({ method, body: data })
const id = (value) => encodeURIComponent(value)
const modelDefaults = {
  max_context_tokens: 2048, max_output_tokens: 512,
  default_context_tokens: 2048, default_output_tokens: 512, default_temperature: 0.7,
}

function EditButton({ onClick, label }) {
  return <Button size="icon-sm" variant="ghost" aria-label={label} title={label} onClick={onClick}><Pencil /></Button>
}

function initials(name) {
  return name.split(/\s+/).slice(0, 2).map((word) => word[0]).join("").toUpperCase()
}

export function Models() {
  const [page, setPage] = useState(0)
  const [editing, setEditing] = useState(null)
  const data = useRows("/models?" + range(page))
  const close = () => setEditing(null)
  const columns = [
    ["Model", (row) => <div><strong>{row.alias}</strong><small>{row.ollama_tag}</small></div>],
    ["Status", (row) => <Status label={row.is_active ? "Active" : "Inactive"} />],
    ["Context limit", (row) => count(row.max_context_tokens), "numeric"],
    ["Output limit", (row) => count(row.max_output_tokens), "numeric"],
    ["Actions", (row) => <EditButton label={"Edit " + row.alias} onClick={() => setEditing(row)} />, "actions"],
  ]
  return <>
    <PageTitle title="Models" description="Register Ollama models and set their generation limits." action={<Button onClick={() => setEditing({})}><Plus /> Add model</Button>} />
    <section className="panel"><Table data={data} columns={columns} rowKey={(row) => row.alias} empty="No models registered. Add a model already installed in Ollama." /><Pager page={page} setPage={setPage} rows={data.rows} size={pageSize} /></section>
    {editing && <Modal title={editing.alias ? "Edit model" : "Add model"} description="The Ollama tag must already exist on your server." onClose={close}>
      <SaveForm submit="Save model" onSuccess={() => { close(); data.reload() }} onCancel={close} action={(form) => admin("/models", body("PUT", {
        alias: form.get("alias"),
        ollama_tag: form.get("ollama_tag"),
        is_active: form.has("is_active"),
        ...Object.fromEntries(Object.keys(modelDefaults).map((key) => [key, Number(form.get(key))])),
      }))}>
        <Field label="Alias" name="alias" hint={editing.alias ? "Aliases cannot change after a model is added." : "Clients request the model by this name."} defaultValue={editing.alias} readOnly={!!editing.alias} required maxLength={100} />
        <Field label="Ollama tag" name="ollama_tag" defaultValue={editing.ollama_tag} placeholder="llama3.2:latest" required maxLength={200} />
        <div className="field-grid">
          {Object.entries({
            max_context_tokens: "Context limit", max_output_tokens: "Output limit",
            default_context_tokens: "Default context", default_output_tokens: "Default output",
            default_temperature: "Temperature",
          }).map(([key, label]) => <Field key={key} name={key} label={label} type="number"
            min={key === "default_temperature" ? 0 : 1} max={key === "default_temperature" ? 2 : 131072}
            step={key === "default_temperature" ? "0.1" : "1"}
            defaultValue={editing[key] ?? modelDefaults[key]} required />)}
        </div>
        <label className="checkbox"><input name="is_active" type="checkbox" defaultChecked={editing.is_active !== false} /> Available to clients</label>
      </SaveForm>
    </Modal>}
  </>
}

export function Users({ onKeys }) {
  const [page, setPage] = useState(0)
  const [editing, setEditing] = useState(null)
  const data = useRows("/users?" + range(page))
  const close = () => setEditing(null)
  const columns = [
    ["User", (row) => <div className="cell-identity"><span className="avatar" aria-hidden="true">{initials(row.name)}</span><div><strong>{row.name}</strong><small>{row.email || "No email"}</small></div></div>],
    ["Status", (row) => <Status label={row.is_active ? "Active" : "Inactive"} />],
    ["Actions", (row) => <div className="row-actions"><Button variant="ghost" size="sm" onClick={() => onKeys(row)}>View keys</Button><EditButton label={"Change status for " + row.name} onClick={() => setEditing(row)} /></div>, "actions"],
  ]
  return <>
    <PageTitle title="Users" description="Create client identities and control their access to the gateway." action={<Button onClick={() => setEditing({})}><Plus /> Add user</Button>} />
    <section className="panel"><Table data={data} columns={columns} empty="No users yet. Add a user to issue their first API key." /><Pager page={page} setPage={setPage} rows={data.rows} size={pageSize} /></section>
    {editing && <Modal title={editing.id ? "Change user status" : "Add user"} description={editing.id ? editing.name : "Users authenticate with the API keys you issue to them."} onClose={close}>
      <SaveForm submit={editing.id ? "Update status" : "Create user"} onSuccess={() => { close(); data.reload() }} onCancel={close} action={(form) => editing.id
        ? admin("/users/" + id(editing.id), body("PATCH", { active: form.has("active") }))
        : admin("/users", body("POST", { name: form.get("name"), email: form.get("email") }))}>
        {editing.id
          ? <label className="checkbox"><input name="active" type="checkbox" defaultChecked={editing.is_active} /> Allow this user’s keys</label>
          : <><Field label="Name" name="name" required maxLength={120} autoFocus /><Field label="Email (optional)" name="email" type="email" maxLength={254} /></>}
      </SaveForm>
    </Modal>}
  </>
}

function keyStatus(key) {
  if (key.revoked_at) return "Revoked"
  if (key.expires_at && Date.parse(key.expires_at) <= Date.now()) return "Expired"
  return "Active"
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
  const [copied, setCopied] = useState(false)
  return <>
    <div className="secret-value"><code>{value}</code><Button variant="outline" size="sm" onClick={async () => {
      try { await navigator.clipboard.writeText(value); setCopied(true) } catch { setCopied(false) }
    }}>{copied ? <Check /> : <Copy />}{copied ? "Copied" : "Copy"}</Button></div>
    <span className="sr-only" role="status">{copied && "API key copied"}</span>
    <div className="form-actions"><Button onClick={onDone}>Done</Button></div>
  </>
}

export function Keys({ user, clearUser }) {
  const [page, setPage] = useState(0)
  const [dialog, setDialog] = useState(null)
  const data = useRows("/keys?" + range(page) + (user ? "&user_id=" + id(user.id) : ""))
  const people = useRows("/users?limit=500")
  const close = () => setDialog(null)
  const key = dialog?.key
  const owners = user && !people.rows.some((person) => person.id === user.id)
    ? [user, ...people.rows] : people.rows
  const columns = [
    ["Key", (row) => <div><strong>{row.name}</strong><small><code>{row.key_prefix}…</code></small></div>],
    ["Owner", (row) => people.rows.find((person) => person.id === row.user_id)?.name || <code>{row.user_id.slice(0, 8)}</code>],
    ["Status", (row) => <Status label={keyStatus(row)} />],
    ["Requests/min", (row) => count(row.requests_per_minute), "numeric"],
    ["Daily tokens", (row) => count(row.total_token_limit), "numeric"],
    ["Expires (UTC)", (row) => row.expires_at ? time(row.expires_at) : "Never"],
    ["Actions", (row) => !row.revoked_at && <div className="row-actions">
      <EditButton label={"Edit " + row.name} onClick={() => setDialog({ type: "edit", key: row })} />
      <Button size="sm" variant="danger" onClick={() => setDialog({ type: "revoke", key: row })}>Revoke</Button>
    </div>, "actions"],
  ]
  return <>
    <PageTitle title="API keys" description="Issue client keys, set quotas, and revoke access." action={<Button onClick={() => setDialog({ type: "create" })}><Plus /> Create key</Button>} />
    {user && <div className="filter-row"><span>Showing keys for <strong>{user.name}</strong></span><Button size="sm" variant="ghost" onClick={() => { setPage(0); clearUser() }}>Show all users</Button></div>}
    <section className="panel"><Table data={data} columns={columns} empty="No keys found. Create a key to give a user access." /><Pager page={page} setPage={setPage} rows={data.rows} size={pageSize} /></section>
    {dialog?.type === "reveal" && <Modal title="API key created" description="Copy this key now. Wickport will only show it once." onClose={close}><KeyValue value={dialog.value} onDone={close} /></Modal>}
    {dialog?.type === "revoke" && <Modal title="Revoke API key" description={"Clients using “" + key.name + "” will lose access immediately. This cannot be undone."} onClose={close}>
      <SaveForm action={() => admin("/keys/" + id(key.id), { method: "DELETE" })} onSuccess={() => { close(); data.reload() }} onCancel={close} submit="Revoke key" variant="destructive" />
    </Modal>}
    {["create", "edit"].includes(dialog?.type) && <Modal title={key ? "Edit API key" : "Create API key"} description="Daily token allowances reset at midnight UTC. Leave an allowance blank for no limit on that field." onClose={close}>
      <SaveForm submit={key ? "Save key" : "Create key"} onCancel={close} onSuccess={(result) => {
        data.reload()
        setDialog(result ? { type: "reveal", value: result.api_key } : null)
      }} action={(form) => key
        ? admin("/keys/" + id(key.id), body("PATCH", keyChanges(form)))
        : admin("/keys", body("POST", { ...keyChanges(form), user_id: form.get("user_id") }))}>
        {!key && <Field label="Owner" hint={!people.loading && !people.rows.length ? "Add a user before creating a key." : people.error}>
          <Select name="user_id" defaultValue={user?.id || ""} required><option value="" disabled>Select a user</option>{owners.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}</Select>
        </Field>}
        <Field label="Key name" name="name" defaultValue={key?.name} required maxLength={120} />
        <div className="field-grid">
          <Field label="Requests per minute" name="requests_per_minute" type="number" min={1} defaultValue={key?.requests_per_minute ?? 10} required />
          <Field label="Daily input tokens" name="input_token_limit" type="number" min={0} defaultValue={key ? key.input_token_limit ?? "" : 10000} />
          <Field label="Daily output tokens" name="output_token_limit" type="number" min={0} defaultValue={key ? key.output_token_limit ?? "" : 10000} />
          <Field label="Daily total tokens" name="total_token_limit" type="number" min={0} defaultValue={key?.total_token_limit ?? ""} />
        </div>
        <Field label="Expiration (UTC, optional)" name="expires_at" type="datetime-local" defaultValue={key?.expires_at?.slice(0, 16)} />
      </SaveForm>
    </Modal>}
  </>
}
