import { cn } from "@/lib/utils"

export function Switch({ label, className, ...props }) {
  return <label className={cn("switch", className)}>
    <input type="checkbox" role="switch" {...props} />
    <span>{label}</span>
  </label>
}
