import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import { ICON } from '../icons'
import type { World } from '../lib/api'
import { useAction, useWorlds } from '../lib/queries'
import { ago, formatWhen } from '../lib/time'
import { Empty, Loader, Panel, PixelIcon, SlotRow, Tile } from '../ui'

function kind(w: World): [string, string] {
  if (w.name.startsWith('world-before-restore-')) return ['Before a restore', ICON.chest]
  if (w.name.startsWith('world-failed-')) return ['From a failed update', ICON.barrier]
  if (/^world-\d/.test(w.name)) return ['Previous world', ICON.map]
  return [w.name, ICON.map]
}

export function Worlds({ busy }: { busy: boolean }) {
  const { data, isPending } = useWorlds()
  const { run } = useAction()
  const [selected, setSelected] = useState<World | null>(null)
  const close = () => setSelected(null)

  if (isPending || !data) return <div className="center"><Loader /></div>
  return (
    <>
      <Panel note="A new world archives the current one first, so you can switch back to it here.">
        <div className="feature">
          <Tile icon={ICON.tree} label="New world" danger disabled={busy}
            onClick={() => run('rw:ok', 'Start a new world? The current one is archived and players join a freshly generated world.')} />
          <div className="feature-text">
            <strong>Current world</strong>
            <span>What players join right now, <span className="num">{data.live_mb.toFixed(0)} MB</span> on disk.</span>
          </div>
        </div>
      </Panel>
      {data.worlds.length === 0 ? (
        <Empty title="No archived worlds">
          Starting a new world, restoring a backup or a failed update archives the current one here.
        </Empty>
      ) : (
        <Panel title="Archived" note="Archived worlds are never deleted automatically. Tap one to switch to it.">
          <div className="slots">
            {data.worlds.map((w) => {
              const [title, icon] = kind(w)
              return (
                <SlotRow key={w.name} icon={<PixelIcon art={icon} size={30} />} title={title}
                  sub={`${formatWhen(w.unix)}, ${ago(w.unix)}`} side={`${Math.round(w.mb)} MB`} onClick={() => setSelected(w)} />
              )
            })}
          </div>
        </Panel>
      )}
      <Sheet open={selected != null} onClose={close}
        title={selected && <span className="sheet-head"><PixelIcon art={kind(selected)[1]} size={30} />{kind(selected)[0]}</span>}>
        {selected && (
          <>
            <p className="sheet-note">
              Archived {formatWhen(selected.unix)}, {Math.round(selected.mb)} MB. Switching restarts the server on this world.
              The current world is archived, so you can switch back.
            </p>
            <div className="tiles two">
              <Tile icon={ICON.portal} label="Switch to it" disabled={busy}
                onClick={() => { close(); run(`ws!:${selected.name}`, 'Switch to this world? The server restarts.') }} />
              <Tile icon={ICON.trash} label="Delete" danger
                onClick={() => { close(); run(`wd!:${selected.name}`, "Delete this world for good? This can't be undone.") }} />
            </div>
          </>
        )}
      </Sheet>
    </>
  )
}
