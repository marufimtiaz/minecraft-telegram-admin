import { ButtonCell, Cell, List, Placeholder, Section, Spinner } from '@telegram-apps/telegram-ui'
import { Archive, History, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import type { Backup } from '../lib/api'
import { useAction, useBackups } from '../lib/queries'
import { ago, formatWhen } from '../lib/time'

const label = (b: Backup) => (b.unix ? formatWhen(b.unix) : b.name)

export function Backups({ busy }: { busy: boolean }) {
  const { data, isPending } = useBackups()
  const { run } = useAction()
  const [selected, setSelected] = useState<Backup | null>(null)
  const close = () => setSelected(null)

  if (isPending) return <div className="center"><Spinner size="m" /></div>
  const backups = data ?? []
  return (
    <List>
      <Section>
        <ButtonCell before={<Archive size={22} />} disabled={busy} onClick={() => run('/backup')}>
          Back up now
        </ButtonCell>
      </Section>
      {backups.length === 0 ? (
        <Placeholder header="No backups yet" description="The weekly job makes one every Sunday if the world changed." />
      ) : (
        <Section header={`${backups.length} backup${backups.length === 1 ? '' : 's'}`}
          footer="Kept for 30 days. A new one is made every Sunday when the world has changed.">
          {backups.map((b) => (
            <Cell key={b.name} onClick={() => setSelected(b)}
              subtitle={b.unix ? ago(b.unix) : undefined}
              after={b.mb != null ? <span className="muted num">{b.mb} MB</span> : undefined}>
              {label(b)}
            </Cell>
          ))}
        </Section>
      )}
      <Sheet open={selected != null} onClose={close} title={selected && label(selected)}>
        {selected && (
          <List>
            <Section footer="The server restarts on this backup. The current world is archived first, so nothing is lost.">
              <ButtonCell before={<History size={22} />} disabled={busy}
                onClick={() => { close(); run(`rs!:${selected.name}`, `Restore the backup from ${label(selected)}?`) }}>
                Restore this backup
              </ButtonCell>
            </Section>
            <Section>
              <ButtonCell mode="destructive" before={<Trash2 size={22} />}
                onClick={() => { close(); run(`bd!:${selected.name}`, `Delete the backup from ${label(selected)}? This can't be undone.`) }}>
                Delete backup
              </ButtonCell>
            </Section>
          </List>
        )}
      </Sheet>
    </List>
  )
}
