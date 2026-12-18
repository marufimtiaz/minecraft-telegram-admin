import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import type { World } from '../lib/api'
import { useAction, useWorlds } from '../lib/queries'
import { ago, formatWhen } from '../lib/time'
import { Button, Empty, Loader, Panel, SlotRow } from '../ui'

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

  if (isPending || !data) return <div className="center"><Loader /></div>
  return (
    <>
      <Panel title="Current world">
        <p style={{ margin: 0 }}>What players join right now. <span className="num">{data.live_mb.toFixed(0)} MB</span> on disk.</p>
      </Panel>
      {data.worlds.length === 0 ? (
        <Empty title="No archived worlds">
          Starting a new world, restoring a backup or a failed update archives the current one here.
        </Empty>
      ) : (
        <Panel title="Archived" note="Archived worlds are never deleted automatically.">
          <div className="slots">
            {data.worlds.map((w) => (
              <SlotRow key={w.name} title={title(w)} sub={`${formatWhen(w.unix)}, ${ago(w.unix)}`}
                side={`${Math.round(w.mb)} MB`} onClick={() => setSelected(w)} />
            ))}
          </div>
        </Panel>
      )}
      <Sheet open={selected != null} onClose={close} title={selected && title(selected)}>
        {selected && (
          <>
            <Button disabled={busy}
              onClick={() => { close(); run(`ws!:${selected.name}`, 'Switch to this world? The server restarts.') }}>
              Switch to this world
            </Button>
            <p className="sheet-note">The server restarts on this world. The current world is archived, so you can switch back.</p>
            <Button danger
              onClick={() => { close(); run(`wd!:${selected.name}`, "Delete this world for good? This can't be undone.") }}>
              Delete world
            </Button>
          </>
        )}
      </Sheet>
    </>
  )
}
