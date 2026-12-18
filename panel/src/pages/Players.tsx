import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import type { ServerState } from '../lib/api'
import { useAction, useCommand, usePlayerList } from '../lib/queries'
import { alert } from '../lib/telegram'
import { ago } from '../lib/time'
import { Button, Empty, Panel, PlayerHead, SlotRow } from '../ui'

function played(secs: number) {
  const m = Math.round(secs / 60)
  return m < 60 ? `${m} min played` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''} played`
}

export function Players({ state }: { state: ServerState }) {
  const { run } = useAction()
  const command = useCommand()
  const { data: list } = usePlayerList()
  const [selected, setSelected] = useState<string | null>(null)
  const p = state.status.players
  const close = () => setSelected(null)

  if (state.status.state !== 'running' || !p) {
    return <Empty title="Server is offline">Players show up here once it's running.</Empty>
  }
  const online = new Set(p.names)
  const ops = new Set(list?.ops)
  const banned = new Map(list?.banned.map((b) => [b.name, b.reason]))
  const offline = (list?.known ?? []).filter((k) => !online.has(k.name)).sort((a, b) => b.last - a.last)
  const known = new Map(list?.known.map((k) => [k.name, k]))
  const tag = (name: string) => (ops.has(name) ? 'Op' : banned.has(name) ? 'Banned' : undefined)

  async function act(cmd: string, question?: string) {
    close()
    const out = await command(cmd, question)
    if (out) await alert(out)
  }

  const row = (name: string, sub?: string) => (
    <SlotRow key={name} icon={<PlayerHead name={name} />} title={name} sub={sub} side={tag(name)}
      onClick={() => setSelected(name)} />
  )
  const info = selected ? known.get(selected) : undefined

  return (
    <>
      <Panel title={`${p.online} of ${p.max} online`}
        note={p.names.length ? 'Tap a player for more.' : state.address ? `Players join at ${state.address}.` : undefined}>
        {p.names.length > 0 && <div className="slots">{p.names.map((n) => row(n, known.get(n) && played(known.get(n)!.secs)))}</div>}
      </Panel>

      <Panel title="Everyone who's played" note={offline.length ? undefined : 'Players show up here once they have played.'}>
        {offline.length > 0 && (
          <div className="slots">{offline.map((k) => row(k.name, `seen ${ago(k.last)}, ${played(k.secs)}`))}</div>
        )}
      </Panel>

      {banned.size > 0 && (
        <Panel title="Banned">
          <div className="slots">{[...banned.keys()].map((n) => row(n, banned.get(n) || undefined))}</div>
        </Panel>
      )}

      <Sheet open={selected != null} onClose={close}
        title={selected && <span style={{ display: 'flex', alignItems: 'center', gap: 12 }}><PlayerHead name={selected} size={40} />{selected}</span>}>
        {selected && (
          <>
            {info && (
              <p className="sheet-note">
                {online.has(selected) ? 'Online now' : `Last seen ${ago(info.last)}`}, {played(info.secs)}.
                First seen {ago(info.first)}.
              </p>
            )}
            <Button onClick={() => { close(); run(`rp!:${selected}`, `Reset ${selected}'s password?`) }}>
              Reset password
            </Button>
            {ops.has(selected)
              ? <Button onClick={() => act(`deop ${selected}`, `Take operator rights from ${selected}?`)}>Remove op</Button>
              : <Button onClick={() => act(`op ${selected}`, `Make ${selected} an operator? Ops can run every command, including stopping the server.`)}>Make op</Button>}
            {online.has(selected) && (
              <Button onClick={() => { close(); run(`kick:${selected}`, `Kick ${selected}?`) }}>Kick from server</Button>
            )}
            {banned.has(selected)
              ? <Button onClick={() => act(`pardon ${selected}`, `Unban ${selected}?`)}>Unban</Button>
              : <Button danger onClick={() => act(`ban ${selected}`, `Ban ${selected}? They can't join until you unban them.`)}>Ban</Button>}
          </>
        )}
      </Sheet>
    </>
  )
}
