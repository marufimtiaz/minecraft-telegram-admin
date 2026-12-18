import { Modal } from '@telegram-apps/telegram-ui'
import { useEffect, type ReactNode } from 'react'
import { bindBackButton } from '../lib/telegram'

/** Bottom sheet for an item's actions; Telegram's back button closes it. */
export function Sheet({ open, onClose, title, children }: {
  open: boolean
  onClose: () => void
  title: ReactNode
  children: ReactNode
}) {
  useEffect(() => bindBackButton(open, onClose), [open, onClose])
  return (
    <Modal open={open} onOpenChange={(o) => !o && onClose()} header={<Modal.Header />}>
      <div className="sheet-body">
        <h2 className="sheet-title">{title}</h2>
        {children}
      </div>
    </Modal>
  )
}
