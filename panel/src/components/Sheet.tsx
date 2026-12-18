import { useEffect, useRef, type ReactNode } from 'react'
import { bindBackButton } from '../lib/telegram'
import './Sheet.css'

/** Bottom sheet for an item's actions. Tapping outside or Telegram's back button closes it. */
export function Sheet({ open, onClose, title, children }: {
  open: boolean
  onClose: () => void
  title: ReactNode
  children: ReactNode
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])
  useEffect(() => bindBackButton(open, onClose), [open, onClose])
  return (
    <dialog ref={ref} className="sheet raised" onClose={onClose}
      onClick={(e) => { if (e.target === e.currentTarget) onClose() }}>
      <div className="sheet-body">
        <h2 className="sheet-title">{title}</h2>
        {children}
      </div>
    </dialog>
  )
}
