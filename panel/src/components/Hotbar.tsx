import { PixelIcon } from '../ui'
import './Hotbar.css'

/** Bottom navigation drawn as a hotbar: one slot per tab, the selected slot framed. */
export function Hotbar<T extends string>({ tabs, value, onChange }: {
  tabs: readonly { id: T; text: string; icon: string }[]
  value: T
  onChange: (id: T) => void
}) {
  return (
    <nav className="hotbar" aria-label="Sections">
      <div className="hotbar-slots">
        {tabs.map((t) => (
          <button key={t.id} type="button" className={`hotbar-slot${t.id === value ? ' selected' : ''}`}
            aria-current={t.id === value ? 'page' : undefined} onClick={() => onChange(t.id)}>
            <PixelIcon art={t.icon} size={24} />
            <span>{t.text}</span>
          </button>
        ))}
      </div>
    </nav>
  )
}
