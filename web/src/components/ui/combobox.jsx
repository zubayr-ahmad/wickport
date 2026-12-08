import { useState } from "react"
import * as Popover from "@radix-ui/react-popover"
import { Command } from "cmdk"
import { Check, ChevronsUpDown, Search } from "lucide-react"
import { cn } from "@/lib/utils"

export function Combobox({ name, options, defaultValue = "", placeholder, searchPlaceholder, empty, required, className }) {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState(defaultValue)
  const selected = options.find((option) => option.value === value)
  return <Popover.Root open={open} onOpenChange={setOpen}>
    <Popover.Trigger className={cn("field-control select-trigger", className)} data-placeholder={selected ? undefined : ""} role="combobox" aria-expanded={open}>
      <span>{selected?.label || placeholder}</span>
      <ChevronsUpDown aria-hidden="true" />
    </Popover.Trigger>
    <input className="sr-only" tabIndex={-1} aria-hidden="true" name={name} value={value} required={required} onChange={() => {}} />
    <Popover.Portal>
      <Popover.Content className="popover select-content" align="start" sideOffset={4}>
        <Command className="command">
          <div className="command-search"><Search aria-hidden="true" /><Command.Input placeholder={searchPlaceholder} /></div>
          <Command.List>
            <Command.Empty>{empty}</Command.Empty>
            {options.map((option) => <Command.Item key={option.value} value={option.label + " " + option.value} className="menu-item"
              onSelect={() => { setValue(option.value); setOpen(false) }}>
              <span>{option.label}{option.hint && <small>{option.hint}</small>}</span>
              {option.value === value && <Check className="menu-check" />}
            </Command.Item>)}
          </Command.List>
        </Command>
      </Popover.Content>
    </Popover.Portal>
  </Popover.Root>
}
