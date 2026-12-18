import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import { ICON } from '../icons'
import type { Backup } from '../lib/api'
import { useAction, useBackups } from '../lib/queries'
import { ago, formatWhen } from '../lib/time'
import { Empty, Loader, Panel, PixelIcon, SlotRow, Tile } from '../ui'

const label = (b: Backup) => (b.unix ? formatWhen(b.unix) : b.name)

export function Backups({ busy }: { busy: boolean }) {
  const { data, isPending } = useBackups()
  const { run } = useAction()
  const [selected, setSelected] = useState<Backup | null>(null)
  const close = () => setSelected(null)

  if (isPending) return <div className="center"><Loader /></div>
  const backups = data ?? []
  const latest = backups[0]
  const sized = backups.filter((b) => b.mb != null)
  const total = sized.reduce((n, b) => n + b.mb!, 0)
  return (
    <>
      <Panel note="Kept for 30 days. A new one is made every Sunday when the world has changed.">
        <div className="feature">
          <Tile icon={ICON.chest} label="Back up now" disabled={busy} onClick={() => run('/backup')} />
          <div className="feature-text">
            <strong>{latest?.unix ? `Last backup ${ago(latest.unix)}` : latest ? 'Backups found' : 'No backups yet'}</strong>
            {backups.length > 0 && <span>{backups.length} kept{sized.length > 0 && `, ${total >= 1024 ? `${(total / 1024).toFixed(1)} GB` : `${Math.round(total)} MB`} in all`}</span>}
          </div>
        </div>
      </Panel>
      {backups.length === 0 ? (
        <Empty title="No backups yet">The weekly job makes one every Sunday if the world changed.</Empty>
      ) : (
        <Panel title="Restore points" note="Tap one to restore it or delete it.">
          <div className="slots">
            {backups.map((b, i) => (
              <SlotRow key={b.name} icon={<PixelIcon art={ICON.chest} size={30} />} title={label(b)}
                sub={[b.unix && ago(b.unix), i === 0 && 'newest'].filter(Boolean).join(', ') || undefined}
                side={b.mb != null ? `${b.mb} MB` : undefined} onClick={() => setSelected(b)} />
            ))}
          </div>
        </Panel>
      )}
      <Sheet open={selected != null} onClose={close}
        title={selected && <span className="sheet-head"><PixelIcon art={ICON.chest} size={30} />{label(selected)}</span>}>
        {selected && (
          <>
            <p className="sheet-note">
              {selected.unix ? `Made ${ago(selected.unix)}` : selected.name}{selected.mb != null && `, ${selected.mb} MB`}.
              Restoring restarts the server on this backup. The current world is archived first, so nothing is lost.
            </p>
            <div className="tiles two">
              <Tile icon={ICON.restart} label="Restore" disabled={busy}
                onClick={() => { close(); run(`rs!:${selected.name}`, `Restore the backup from ${label(selected)}?`) }} />
              <Tile icon={ICON.trash} label="Delete" danger
                onClick={() => { close(); run(`bd!:${selected.name}`, `Delete the backup from ${label(selected)}? This can't be undone.`) }} />
            </div>
          </>
        )}
      </Sheet>
    </>
  )
}
