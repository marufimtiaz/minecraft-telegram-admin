import { ButtonCell, Cell, List, Placeholder, Section, Spinner } from '@telegram-apps/telegram-ui'
import { ArrowLeftRight, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import type { World } from '../lib/api'
import { useAction, useWorlds } from '../lib/queries'
import { ago, formatWhen } from '../lib/time'

function title(w: World) {
  if (w.name.startsWith('world-before-restore-')) return 'Before a restore'
  if (w.name.startsWith('world-failed-')) return 'From a failed update'
  if (/^world-\d/.test(w.name)) return 'Previous world'
  return w.name
}

export function Worlds({ busy }: { busy: boolean }) {
  const { data, isPending } = useWorlds()
  const { run } = useAction()
  const [selected, setSelected] = useState<World | null>(null)
  const close = () => setSelected(null)

  if (isPending || !data) return <div className="center"><Spinner size="m" /></div>
  return (
    <List>
      <Section>
        <Cell after={<span className="muted num">{data.live_mb.toFixed(0)} MB</span>} subtitle="What players join">
          Current world
        </Cell>
      </Section>
      {data.worlds.length === 0 ? (
        <Placeholder header="No archived worlds"
          description="Starting a new world, restoring a backup or a failed update archives the current one here." />
      ) : (
        <Section header="Archived" footer="Archived worlds are never deleted automatically.">
          {data.worlds.map((w) => (
            <Cell key={w.name} onClick={() => setSelected(w)}
              subtitle={`${formatWhen(w.unix)}, ${ago(w.unix)}`}
              after={<span className="muted num">{Math.round(w.mb)} MB</span>}>
              {title(w)}
            </Cell>
          ))}
        </Section>
      )}
      <Sheet open={selected != null} onClose={close} title={selected && title(selected)}>
        {selected && (
          <List>
            <Section footer="The server restarts on this world. The current world is archived, so you can switch back.">
              <ButtonCell before={<ArrowLeftRight size={22} />} disabled={busy}
                onClick={() => { close(); run(`ws!:${selected.name}`, `Switch to this world? The server restarts.`) }}>
                Switch to this world
              </ButtonCell>
            </Section>
            <Section>
              <ButtonCell mode="destructive" before={<Trash2 size={22} />}
                onClick={() => { close(); run(`wd!:${selected.name}`, `Delete this world for good? This can't be undone.`) }}>
                Delete world
              </ButtonCell>
            </Section>
          </List>
        )}
      </Sheet>
    </List>
  )
}
