import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import type { Backup } from '../lib/api'
import { useAction, useBackups } from '../lib/queries'
import { ago, formatWhen } from '../lib/time'
import { Button, Empty, Loader, Panel, SlotRow } from '../ui'

const label = (b: Backup) => (b.unix ? formatWhen(b.unix) : b.name)

export function Backups({ busy }: { busy: boolean }) {
  const { data, isPending } = useBackups()
  const { run } = useAction()
  const [selected, setSelected] = useState<Backup | null>(null)
  const close = () => setSelected(null)

  if (isPending) return <div className="center"><Loader /></div>
  const backups = data ?? []
  return (
    <>
      <div className="btn-stack">
        <Button disabled={busy} onClick={() => run('/backup')}>Back up now</Button>
      </div>
      {backups.length === 0 ? (
        <Empty title="No backups yet">The weekly job makes one every Sunday if the world changed.</Empty>
      ) : (
        <Panel title={`${backups.length} backup${backups.length === 1 ? '' : 's'}`}
          note="Kept for 30 days. A new one is made every Sunday when the world has changed.">
          <div className="slots">
            {backups.map((b) => (
              <SlotRow key={b.name} title={label(b)} sub={b.unix ? ago(b.unix) : undefined}
                side={b.mb != null ? `${b.mb} MB` : undefined} onClick={() => setSelected(b)} />
            ))}
          </div>
        </Panel>
      )}
      <Sheet open={selected != null} onClose={close} title={selected && label(selected)}>
        {selected && (
          <>
            <Button disabled={busy}
              onClick={() => { close(); run(`rs!:${selected.name}`, `Restore the backup from ${label(selected)}?`) }}>
              Restore this backup
            </Button>
            <p className="sheet-note">The server restarts on this backup. The current world is archived first, so nothing is lost.</p>
            <Button danger
              onClick={() => { close(); run(`bd!:${selected.name}`, `Delete the backup from ${label(selected)}? This can't be undone.`) }}>
              Delete backup
            </Button>
          </>
        )}
      </Sheet>
    </>
  )
}
