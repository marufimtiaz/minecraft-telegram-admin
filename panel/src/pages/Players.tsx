import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import type { ServerState } from '../lib/api'
import { useAction } from '../lib/queries'
import { Button, Empty, Panel, PlayerHead, SlotRow } from '../ui'

export function Players({ state }: { state: ServerState }) {
  const { run } = useAction()
  const [selected, setSelected] = useState<string | null>(null)
  const p = state.status.players
  const close = () => setSelected(null)

  if (state.status.state !== 'running' || !p) {
    return <Empty title="Server is offline">Players show up here once it's running.</Empty>
  }
  if (p.names.length === 0) {
    return (
      <Empty title="Nobody's playing">
        {state.address ? `Players join at ${state.address}. Up to ${p.max} at once.` : `Up to ${p.max} people can play at once.`}
      </Empty>
    )
  }
  return (
    <>
      <Panel title={`${p.online} of ${p.max} online`} note="Tap a player to kick them or reset their password.">
        <div className="slots">
          {p.names.map((name) => (
            <SlotRow key={name} icon={<PlayerHead name={name} />} title={name} onClick={() => setSelected(name)} />
          ))}
        </div>
      </Panel>
      <Sheet open={selected != null} onClose={close}
        title={selected && <span style={{ display: 'flex', alignItems: 'center', gap: 12 }}><PlayerHead name={selected} size={40} />{selected}</span>}>
        <Button onClick={() => { close(); run(`rp!:${selected}`, `Reset ${selected}'s password?`) }}>
          Reset password
        </Button>
        <p className="sheet-note">Removes their registration. Next time they join, they pick a new password with /register.</p>
        <Button danger onClick={() => { close(); run(`kick:${selected}`, `Kick ${selected}?`) }}>
          Kick from server
        </Button>
      </Sheet>
    </>
  )
}
