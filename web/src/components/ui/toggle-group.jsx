import { cn } from "@/lib/utils"

export function ToggleGroup({ label, value, onChange, options, className }) {
  return <div className={cn("toggle-group", className)} role="group" aria-label={label}>
    {options.map(([option, text]) => <button key={option} type="button" aria-pressed={value === option} onClick={() => onChange(option)}>{text}</button>)}
  </div>
}
