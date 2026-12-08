import { useEffect, useState } from "react"
import { CircleAlert, CircleCheck } from "lucide-react"

const listeners = new Set()
let lastId = 0

export function toast(message, tone = "success") {
  const item = { id: ++lastId, message, tone }
  listeners.forEach((listener) => listener(item))
}

export function Toaster() {
  const [items, setItems] = useState([])
  useEffect(() => {
    const show = (item) => {
      setItems((current) => [...current, item])
      setTimeout(() => setItems((current) => current.filter(({ id }) => id !== item.id)), 4000)
    }
    listeners.add(show)
    return () => listeners.delete(show)
  }, [])
  return <div className="toaster" role="status" aria-live="polite">
    {items.map(({ id, message, tone }) => <div className={"toast " + tone} key={id}>
      {tone === "error" ? <CircleAlert aria-hidden="true" /> : <CircleCheck aria-hidden="true" />}{message}
    </div>)}
  </div>
}
