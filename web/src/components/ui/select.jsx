import { ChevronDown } from "lucide-react"
import { cn } from "@/lib/utils"

export function Select({ className, children, ...props }) {
  return <span className={cn("select", className)}>
    <select {...props}>{children}</select>
    <ChevronDown aria-hidden="true" />
  </span>
}
