import { useEffect, useRef, useState } from "react"
import { ArrowUp, KeyRound, MessageSquare, Square } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Select } from "@/components/ui/select"
import { availableModels, streamChat } from "@/lib/api"
import { Field, Notice, PageTitle, SaveForm } from "./common"

export function Playground() {
  const [connection, setConnection] = useState(null)
  const [model, setModel] = useState("")
  const [messages, setMessages] = useState([])
  const [reply, setReply] = useState("")
  const [draft, setDraft] = useState("")
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const controller = useRef(null)
  useEffect(() => () => controller.current?.abort(), [])

  function sendOnEnter(event) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) send(event)
  }

  async function send(event) {
    event.preventDefault()
    if (!draft.trim() || !model || controller.current) return
    const abort = new AbortController()
    controller.current = abort
    const prompt = draft.trim()
    const next = [...messages, { role: "user", content: prompt }]
    setMessages(next)
    setDraft("")
    setError("")
    setReply("")
    setBusy(true)
    let answer = ""
    try {
      await streamChat(connection.key, model, next, (delta) => {
        answer += delta
        setReply(answer)
      }, abort.signal)
      setMessages([...next, { role: "assistant", content: answer }])
    } catch (failure) {
      setMessages(messages)
      setDraft(prompt)
      if (!abort.signal.aborted) setError(failure.message)
    } finally {
      controller.current = null
      setReply("")
      setBusy(false)
    }
  }

  return <>
    <PageTitle title="Playground" description="Send a test chat through the gateway with a client API key." />
    {!connection ? <section className="panel connection">
      <span className="icon-tile"><KeyRound size={16} /></span>
      <h2>Connect with an API key</h2><p>Requests here use the key’s rate and token limits. The key stays in this page until you leave.</p>
      <SaveForm submit="Connect" onSuccess={({ key, models }) => {
        setConnection({ key, models }); setModel(models[0]?.name || models[0]?.model || "")
      }} action={async (form) => {
        const key = form.get("key").trim()
        return { key, models: await availableModels(key) }
      }}>
        <Field label="API key" name="key" type="password" autoComplete="off" placeholder="wickport_…" required />
      </SaveForm>
    </section> : <section className="panel">
      <div className="panel-heading">
        <label className="filter-control"><span>Model</span><Select value={model} disabled={busy || !model} onChange={(event) => setModel(event.target.value)}>
          {connection.models.map((item) => <option key={item.name || item.model}>{item.name || item.model}</option>)}
        </Select></label>
        <div className="row-actions">
          <Button size="sm" variant="ghost" disabled={busy || !messages.length} onClick={() => { setMessages([]); setError("") }}>Clear chat</Button>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => { setConnection(null); setMessages([]); setDraft(""); setError("") }}>Disconnect</Button>
        </div>
      </div>
      <div className="conversation" role="log" aria-label="Conversation">
        {!messages.length && !busy && <div className="empty"><MessageSquare size={24} />{model ? "Send a message to start the conversation." : "There are no active models for this key."}</div>}
        {messages.map((message, index) => <article className={"message " + message.role} key={index}><strong>{message.role === "user" ? "You" : "Assistant"}</strong><p>{message.content}</p></article>)}
        {busy && <article className="message assistant" aria-live="off"><strong>Assistant</strong><p>{reply || "Waiting for the model…"}</p></article>}
      </div>
      <form className="composer" onSubmit={send}>
        <Notice>{error}</Notice>
        <label className="sr-only" htmlFor="message">Message</label>
        <textarea id="message" rows="3" placeholder="Write a message…" value={draft} disabled={busy} onChange={(event) => setDraft(event.target.value)} onKeyDown={sendOnEnter} />
        <footer>
          <span>Enter to send, Shift + Enter for a new line</span>
          {busy ? <Button variant="outline" onClick={() => controller.current?.abort()}><Square /> Stop</Button>
            : <Button type="submit" disabled={!draft.trim() || !model}><ArrowUp /> Send</Button>}
        </footer>
      </form>
    </section>}
  </>
}
