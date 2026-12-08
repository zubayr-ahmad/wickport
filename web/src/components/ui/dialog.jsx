import * as Dialog from "@radix-ui/react-dialog"
import { X } from "lucide-react"
import { Button } from "@/components/ui/button"

export function Modal({ title, description, onClose, children }) {
  return (
    <Dialog.Root open onOpenChange={(open) => !open && onClose()}>
      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-foreground/40" />
        <Dialog.Content {...(!description && { "aria-describedby": undefined })} className="fixed left-1/2 top-1/2 z-50 max-h-[90dvh] w-[min(calc(100vw-32px),520px)] -translate-x-1/2 -translate-y-1/2 overflow-auto rounded-xl border border-border bg-card p-6 shadow-2xl">
          <div className="mb-6 pr-8">
            <Dialog.Title className="text-lg font-bold leading-tight tracking-tight">{title}</Dialog.Title>
            {description && <Dialog.Description className="mt-1.5 text-sm text-muted-foreground">{description}</Dialog.Description>}
          </div>
          <Dialog.Close asChild><Button variant="ghost" size="icon-sm" className="absolute right-4 top-4" aria-label="Close"><X /></Button></Dialog.Close>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  )
}
