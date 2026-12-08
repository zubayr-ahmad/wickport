import { useState } from "react"
import { Eye, EyeOff } from "lucide-react"
import { cn } from "@/lib/utils"

export function Input({ className, ...props }) {
  return <input className={cn("field-control", className)} {...props} />
}

export function PasswordInput({ className, ...props }) {
  const [visible, setVisible] = useState(false)
  return <span className={cn("password-field", className)}>
    <Input {...props} type={visible ? "text" : "password"} />
    <button type="button" aria-label={visible ? "Hide value" : "Show value"} aria-pressed={visible} onClick={() => setVisible(!visible)}>
      {visible ? <EyeOff /> : <Eye />}
    </button>
  </span>
}
