import * as SelectPrimitive from "@radix-ui/react-select"
import { Check, ChevronDown } from "lucide-react"
import { cn } from "@/lib/utils"

export function Select({ options, placeholder, className, ...props }) {
  return <SelectPrimitive.Root {...props}>
    <SelectPrimitive.Trigger className={cn("field-control select-trigger", className)}>
      <SelectPrimitive.Value placeholder={placeholder} />
      <SelectPrimitive.Icon asChild><ChevronDown aria-hidden="true" /></SelectPrimitive.Icon>
    </SelectPrimitive.Trigger>
    <SelectPrimitive.Portal>
      <SelectPrimitive.Content className="popover select-content" position="popper" sideOffset={4}>
        <SelectPrimitive.Viewport>
          {options.map(([value, label]) => <SelectPrimitive.Item key={value} value={value} className="menu-item">
            <SelectPrimitive.ItemText>{label}</SelectPrimitive.ItemText>
            <SelectPrimitive.ItemIndicator className="menu-check"><Check /></SelectPrimitive.ItemIndicator>
          </SelectPrimitive.Item>)}
        </SelectPrimitive.Viewport>
      </SelectPrimitive.Content>
    </SelectPrimitive.Portal>
  </SelectPrimitive.Root>
}
