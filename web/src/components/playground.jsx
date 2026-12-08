import { Suspense, lazy, useEffect, useRef, useState } from "react"
import { ArrowUp, Bot, KeyRound, MessageSquare, SquarePen, Square, Unplug } from "lucide-react"
import { Button } from "@/components/ui/button"
import { PasswordInput } from "@/components/ui/input"
import { Select } from "@/components/ui/select"
import { Tooltip } from "@/components/ui/tooltip"
import { availableModels, streamChat } from "@/lib/api"
import { CopyButton, Field, Notice, PageTitle, SaveForm, count } from "./common"

const suggestions = [
  "Explain what an API gateway does in two sentences.",
  "Write a haiku about running AI models locally.",
  "List three ways to reduce token usage in a prompt.",
]

const Markdown = lazy(() => import("./markdown").then((module) => ({ default: module.Markdown })))

function Reply({ content, streaming }) {
  return <div className={"markdown" + (streaming ? " streaming" : "")}>
    <Suspense fallback={<p>{content}</p>}><Markdown>{content}</Markdown></Suspense>
  </div>
}

function Stats({ stats }) {
  return <span className="message-stats">
    {count(stats.input_tokens)} in · {count(stats.output_tokens)} out · {(stats.duration / 1000).toFixed(1)} s
  </span>
}

function Connect({ onConnect }) {
  return <section className="panel connection">
    <span className="icon-tile"><KeyRound size={16} /></span>
    <h2>Connect with an API key</h2>
    <p>Chats here use the key’s rate limit and daily budget, like any other client. The key stays in this tab only.</p>
    <SaveForm submit="Connect" onSuccess={onConnect} action={async (form) => {
      const key = form.get("key").trim()
      return { key, models: await availableModels(key) }
    }}>
      <Field label="API key"><PasswordInput name="key" autoComplete="off" placeholder="wickport_…" required autoFocus /></Field>
    </SaveForm>
  </section>
}

export function Playground() {
  const [connection, setConnection] = useState(null)
  const [model, setModel] = useState("")
  const [system, setSystem] = useState("")
  const [temperature, setTemperature] = useState(0.7)
  const [maxTokens, setMaxTokens] = useState("")
  const [messages, setMessages] = useState([])
  const [reply, setReply] = useState("")
  const [draft, setDraft] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const controller = useRef(null)
  const log = useRef(null)
  const composer = useRef(null)
  useEffect(() => () => controller.current?.abort(), [])
  useEffect(() => { log.current?.scrollTo({ top: log.current.scrollHeight }) }, [messages, reply, busy])
  useEffect(() => {
    if (!composer.current) return
    composer.current.style.height = "auto"
    composer.current.style.height = Math.min(composer.current.scrollHeight, 200) + "px"
  }, [draft])

  function sendOnEnter(event) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) send(event)
  }

  async function send(event, text = draft) {
    event.preventDefault()
    const prompt = text.trim()
    if (!prompt || !model || controller.current) return
    const abort = new AbortController()
    controller.current = abort
    const next = [...messages, { role: "user", content: prompt }]
    setMessages(next)
    setDraft("")
    setError("")
    setReply("")
    setBusy(true)
    const started = performance.now()
    let answer = ""
    try {
      const history = next.map(({ role, content }) => ({ role, content }))
      const usage = await streamChat(connection.key, {
        model,
        messages: system.trim() ? [{ role: "system", content: system.trim() }, ...history] : history,
        options: { temperature, num_predict: maxTokens ? Number(maxTokens) : undefined },
      }, (delta) => {
        answer += delta
        setReply(answer)
      }, abort.signal)
      setMessages([...next, { role: "assistant", content: answer, stats: { ...usage, duration: performance.now() - started } }])
    } catch (failure) {
      setMessages(messages)
      setDraft(prompt)
      if (!abort.signal.aborted) setError(failure.message)
    } finally {
      controller.current = null
      setReply("")
      setBusy(false)
      composer.current?.focus()
    }
  }

  function reset() {
    setMessages([])
    setError("")
  }

  if (!connection) return <>
    <PageTitle title="Playground" description="Chat with a model through the gateway, exactly as a client would." />
    <Connect onConnect={({ key, models }) => {
      setConnection({ key, models })
      setModel(models[0]?.name || "")
    }} />
  </>

  return <>
    <PageTitle title="Playground" description="Chat with a model through the gateway, exactly as a client would." />
    <div className="playground">
      <section className="panel chat">
        <div className="panel-heading">
          <div><h2>Chat</h2><p>{model ? "Using " + model : "No model available"}</p></div>
          <Tooltip label="New chat"><Button variant="ghost" size="icon-sm" aria-label="New chat" disabled={busy || !messages.length} onClick={reset}><SquarePen /></Button></Tooltip>
        </div>
        <div className="conversation" ref={log} role="log" aria-label="Conversation">
          {!messages.length && !busy && <div className="chat-empty">
            <span className="empty-icon"><MessageSquare size={20} /></span>
            <strong>{model ? "Start a conversation" : "This key has no active models"}</strong>
            <p>{model ? "Try one of these, or write your own below." : "Enable a model, then reconnect."}</p>
            {model && <div className="suggestions">{suggestions.map((suggestion) => <button key={suggestion} type="button" onClick={(event) => send(event, suggestion)}>{suggestion}</button>)}</div>}
          </div>}
          {messages.map((message, index) => message.role === "user"
            ? <article className="message user" key={index}><p>{message.content}</p></article>
            : <article className="message assistant" key={index}>
              <span className="message-avatar" aria-hidden="true"><Bot size={16} /></span>
              <div><Reply content={message.content} /><footer><Stats stats={message.stats} /><CopyButton value={message.content} label="Copy reply" /></footer></div>
            </article>)}
          {busy && <article className="message assistant" aria-live="off">
            <span className="message-avatar" aria-hidden="true"><Bot size={16} /></span>
            <div>{reply ? <Reply content={reply} streaming /> : <p className="thinking">Thinking</p>}</div>
          </article>}
        </div>
        <form className="composer" onSubmit={send}>
          <Notice>{error}</Notice>
          <div className="composer-box">
            <label className="sr-only" htmlFor="message">Message</label>
            <textarea id="message" ref={composer} rows={1} placeholder={"Message " + (model || "the model") + "…"} value={draft} disabled={busy || !model}
              onChange={(event) => setDraft(event.target.value)} onKeyDown={sendOnEnter} />
            {busy
              ? <Tooltip label="Stop"><Button variant="outline" size="icon" aria-label="Stop generating" onClick={() => controller.current?.abort()}><Square /></Button></Tooltip>
              : <Tooltip label="Send"><Button type="submit" size="icon" aria-label="Send message" disabled={!draft.trim() || !model}><ArrowUp /></Button></Tooltip>}
          </div>
          <small>Enter to send · Shift + Enter for a new line</small>
        </form>
      </section>
      <aside className="panel settings" aria-label="Chat settings">
        <div className="panel-heading"><div><h2>Settings</h2><p>Applied to the next message</p></div></div>
        <div className="form-stack">
          <Field label="Model"><Select value={model} onValueChange={setModel} disabled={busy || !model} placeholder="No models"
            options={connection.models.map((item) => [item.name, item.name])} /></Field>
          <Field label="System prompt" hint="Sent before every message.">
            <textarea rows={4} value={system} placeholder="You are a helpful assistant." onChange={(event) => setSystem(event.target.value)} />
          </Field>
          <label className="form-field">
            <span className="range-label">Temperature<output>{temperature.toFixed(1)}</output></span>
            <input className="range" type="range" min={0} max={2} step={0.1} value={temperature} onChange={(event) => setTemperature(Number(event.target.value))} />
            <small>Lower is focused, higher is creative.</small>
          </label>
          <Field label="Max output tokens" name="max_tokens" type="number" min={1} placeholder="Model default" value={maxTokens} onChange={(event) => setMaxTokens(event.target.value)} />
        </div>
        <footer className="settings-footer">
          <span><KeyRound size={14} aria-hidden="true" /><code>{connection.key.slice(0, 16)}…</code></span>
          <Button variant="ghost" size="sm" disabled={busy} onClick={() => { setConnection(null); reset(); setDraft("") }}><Unplug /> Disconnect</Button>
        </footer>
      </aside>
    </div>
  </>
}
