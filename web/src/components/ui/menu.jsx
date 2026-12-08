import * as DropdownMenu from "@radix-ui/react-dropdown-menu"
import { Ellipsis } from "lucide-react"
import { Button } from "@/components/ui/button"

export function Menu({ label, items }) {
  const visible = items.filter(Boolean)
  return <DropdownMenu.Root modal={false}>
    <DropdownMenu.Trigger asChild><Button variant="ghost" size="icon-sm" aria-label={label}><Ellipsis /></Button></DropdownMenu.Trigger>
    <DropdownMenu.Portal>
      <DropdownMenu.Content className="popover menu-content" align="end" sideOffset={4}>
        {visible.map(({ label, icon: Icon, onSelect, destructive }, index) => [
          destructive && index > 0 && <DropdownMenu.Separator key={label + "-separator"} className="menu-separator" />,
          <DropdownMenu.Item key={label} className={"menu-item" + (destructive ? " destructive" : "")} onSelect={onSelect}><Icon aria-hidden="true" />{label}</DropdownMenu.Item>,
        ])}
      </DropdownMenu.Content>
    </DropdownMenu.Portal>
  </DropdownMenu.Root>
}
