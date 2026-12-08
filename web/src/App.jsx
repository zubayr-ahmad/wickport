import { useEffect, useState } from "react"
import {
  Activity, ArrowUpRight, ChartNoAxesColumnIncreasing, Cpu, KeyRound, LayoutDashboard,
  LogOut, MessageSquare, PanelTop, UsersRound,
} from "lucide-react"
import { Button } from "@/components/ui/button"
import { PasswordInput } from "@/components/ui/input"
import { Toaster } from "@/components/ui/toast"
import { TooltipProvider } from "@/components/ui/tooltip"
import { admin } from "@/lib/api"
import { Field, Notice, PageHeader, SaveForm } from "./components/common"
import { Keys, Models, Users } from "./components/management"
import { Overview, Requests, Usage } from "./components/activity"
import { Playground } from "./components/playground"

const navigation = [
  { id: "overview", label: "Overview", icon: LayoutDashboard, group: "Monitor" },
  { id: "requests", label: "Requests", icon: Activity, group: "Monitor" },
  { id: "usage", label: "Token usage", icon: ChartNoAxesColumnIncreasing, group: "Monitor" },
  { id: "keys", label: "API keys", icon: KeyRound, group: "Manage" },
  { id: "users", label: "Users", icon: UsersRound, group: "Manage" },
  { id: "models", label: "Models", icon: Cpu, group: "Manage" },
  { id: "playground", label: "Playground", icon: MessageSquare, group: "Test" },
]
const groups = [...new Set(navigation.map((item) => item.group))]

function pageFromHash() {
  return navigation.find(({ id }) => window.location.hash === "#" + id)?.id || "overview"
}

function Brand() {
  return <div className="brand">
    <span className="mark" aria-hidden="true"><svg viewBox="0 0 27 24" fill="none">
      <path d="M3 5.5 8 18l5.5-8.5L19 18l5-12.5M10.5 5.5h6" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
    </svg></span>
    <span>Wickport</span>
  </div>
}

function SignIn({ notice, onSuccess }) {
  const [capsLock, setCapsLock] = useState(false)
  return <main className="sign-in">
    <aside className="sign-in-brand">
      <Brand />
      <div className="sign-art" aria-hidden="true"><svg viewBox="0 0 460 320" fill="none">
        <path d="M0 120h109l42-62h158l42 62h109M0 200h109l42 62h158l42-62h109M60 160h98m144 0h98" />
        <path d="M184 131l18 57 28-38 28 38 18-57" className="sign-art-mark" />
        <circle cx="109" cy="120" r="4" /><circle cx="351" cy="120" r="4" />
        <circle cx="109" cy="200" r="4" /><circle cx="351" cy="200" r="4" />
        <rect x="158" y="96" width="144" height="128" rx="18" />
      </svg></div>
      <p>Manage your local model gateway.</p>
    </aside>
    <div className="sign-in-area"><div className="sign-in-form">
      <div className="mobile-brand"><Brand /></div>
      <h1>Operator sign-in</h1>
      <p>Enter the operator email and password for this Wickport instance.</p>
      <Notice>{notice}</Notice>
      <SaveForm submit="Sign in" onSuccess={onSuccess} action={(form) => admin("/session", {
        method: "POST", body: { email: form.get("email"), password: form.get("password") },
      })}>
        <Field label="Email" name="email" type="email" required autoComplete="username" autoFocus />
        <Field label="Password" hint={capsLock && "Caps Lock is on."}>
          <PasswordInput name="password" required autoComplete="current-password" onKeyUp={(event) => setCapsLock(event.getModifierState("CapsLock"))} />
        </Field>
      </SaveForm>
    </div></div>
  </main>
}

export function App() {
  const [session, setSession] = useState("loading")
  const [page, setPage] = useState(pageFromHash)
  const [filters, setFilters] = useState({})
  const [header, setHeader] = useState(null)
  const [error, setError] = useState("")
  useEffect(() => {
    const signal = new AbortController()
    const onHash = () => setPage(pageFromHash())
    const onExpired = () => setSession("signed-out")
    window.addEventListener("hashchange", onHash)
    window.addEventListener("wickport:session-expired", onExpired)
    admin("/session", { signal: signal.signal }).then(
      () => setSession("ready"),
      (failure) => {
        if (signal.signal.aborted) return
        setSession("signed-out")
        if (failure.status !== 401) setError("The console could not reach the gateway. Reload to try again.")
      },
    )
    return () => {
      signal.abort()
      window.removeEventListener("hashchange", onHash)
      window.removeEventListener("wickport:session-expired", onExpired)
    }
  }, [])

  useEffect(() => {
    window.scrollTo(0, 0)
    document.querySelector(".nav-link[aria-current=page]")?.scrollIntoView({ block: "nearest", inline: "nearest" })
  }, [page, session])

  function navigate(next, filter) {
    setFilters(filter ? { [next]: filter } : {})
    window.location.hash = next
    setPage(next)
  }

  async function signOut() {
    setError("")
    try {
      await admin("/session", { method: "DELETE" })
      setFilters({})
      setSession("signed-out")
    } catch (failure) {
      setError(failure.message)
    }
  }

  if (session === "loading") return <div className="loading-screen" role="status"><Brand /><p>Checking session…</p></div>
  if (session === "signed-out") return <SignIn notice={error} onSuccess={() => { setError(""); setSession("ready") }} />

  const clearFilter = () => setFilters({})
  const views = {
    overview: <Overview navigate={navigate} />,
    requests: <Requests filter={filters.requests} clearFilter={clearFilter} />,
    usage: <Usage />,
    keys: <Keys filter={filters.keys} clearFilter={clearFilter} navigate={navigate} />,
    users: <Users onKeys={(user) => navigate("keys", user)} />,
    models: <Models />,
    playground: <Playground />,
  }
  return <TooltipProvider delayDuration={300}><div className="app-shell">
    <a className="skip-link" href="#main-content" onClick={(event) => { event.preventDefault(); document.getElementById("main-content").focus() }}>Skip to content</a>
    <aside className="sidebar">
      <div className="sidebar-head"><Brand /><Button className="mobile-signout" variant="ghost" size="icon" onClick={signOut} aria-label="Sign out"><LogOut /></Button></div>
      <nav aria-label="Console">
        {groups.map((group) => <div className="nav-group" key={group}>
          <span>{group}</span>
          {navigation.filter((item) => item.group === group).map(({ id, label, icon: Icon }) => <a key={id} className="nav-link" href={"#" + id}
            aria-current={page === id ? "page" : undefined} onClick={clearFilter}><Icon size={18} />{label}</a>)}
        </div>)}
      </nav>
      <div className="sidebar-footer">
        <a className="nav-link" href="/docs" target="_blank" rel="noreferrer"><PanelTop size={18} />API reference<ArrowUpRight className="external" size={14} /></a>
        <button className="nav-link" type="button" onClick={signOut}><LogOut size={18} />Sign out</button>
      </div>
    </aside>
    <div className="workspace">
      <header className="workspace-header" ref={setHeader} />
      <main className="workspace-content" id="main-content" tabIndex={-1}>
        <Notice>{error}</Notice>
        <PageHeader value={header}>{views[page]}</PageHeader>
      </main>
    </div>
    <Toaster />
  </div></TooltipProvider>
}
