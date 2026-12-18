import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import { BuilderForm } from '../console/Builder'
import { BUILDERS, type Builder } from '../console/builders'
import { ICON } from '../icons'
import type { ServerState } from '../lib/api'
import { useAction, useCommand, usePlayerList } from '../lib/queries'
import { alert, confirm } from '../lib/telegram'
import { ago } from '../lib/time'
import { Empty, Panel, PixelIcon, PlayerHead, SlotRow, Tile } from '../ui'

// Console forms that act on one player, offered from that player's sheet
const FOR_PLAYER = ['Give items', 'Give effect', 'Heal and feed', 'Game mode', 'Go to player', 'Go to coords', 'Experience',
  'Clear effects', 'Private message', 'Enchanted item', 'Respawn point', 'Kill']
const PLAYER_BUILDERS = FOR_PLAYER.map((s) => BUILDERS.find((b) => b.short === s)).filter((b): b is Builder => !!b)

function played(secs: number) {
  const m = Math.round(secs / 60)
  return m < 1 ? 'under a minute' : m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ''}`
}

export function Players({ state }: { state: ServerState }) {
  const { run } = useAction()
  const command = useCommand()
  const { data: list } = usePlayerList()
  const [selected, setSelected] = useState<string | null>(null)
  const [form, setForm] = useState<Builder | null>(null)
  const p = state.status.players
  const close = () => { setSelected(null); setForm(null) }

  if (state.status.state !== 'running' || !p) {
    return <Empty title="Server is offline">Players show up here once it's running.</Empty>
  }
  const online = new Set(p.names)
  const ops = new Set(list?.ops)
  const banned = new Map(list?.banned.map((b) => [b.name, b.reason]))
  const offline = (list?.known ?? []).filter((k) => !online.has(k.name) && !banned.has(k.name)).sort((a, b) => b.last - a.last)
  const known = new Map(list?.known.map((k) => [k.name, k]))
  const badge = (name: string) => (ops.has(name) ? <PixelIcon art={ICON.crown} size={16} /> : undefined)

  async function act(cmd: string, question?: string) {
    close()
    const out = await command(cmd, question)
    if (out) await alert(out)
  }

  async function runForm(cmds: string[]) {
    if (form?.risky && !(await confirm(`Run /${cmds[0]}?`))) return
    close()
    const outs: string[] = []
    for (const c of cmds) outs.push((await command(c)) || '')
    const out = outs.filter(Boolean).join('\n')
    if (out) await alert(out)
  }

  const row = (name: string, sub?: string) => (
    <SlotRow key={name} icon={<PlayerHead name={name} />} title={name} sub={sub} side={badge(name)}
      onClick={() => setSelected(name)} />
  )
  const info = selected ? known.get(selected) : undefined
  const isOnline = selected != null && online.has(selected)

  return (
    <>
      <Panel title={`${p.online} of ${p.max} online`}
        note={p.names.length ? 'Tap a player to manage them or run commands on them.'
          : state.address ? `Nobody's on. Players join at ${state.address}.` : "Nobody's on."}>
        {p.names.length > 0 && (
          <div className="tiles">
            {p.names.map((n) => (
              <Tile key={n} icon={<PlayerHead name={n} size={44} />} label={n} badge={badge(n)}
                sub={known.get(n) ? `${played(known.get(n)!.secs)} here` : undefined} onClick={() => setSelected(n)} />
            ))}
          </div>
        )}
      </Panel>

      {offline.length > 0 && (
        <Panel title="Offline">
          <div className="slots offline">{offline.map((k) => row(k.name, `seen ${ago(k.last)}, ${played(k.secs)} in this world`))}</div>
        </Panel>
      )}

      {banned.size > 0 && (
        <Panel title="Banned">
          <div className="slots">{[...banned.keys()].map((n) => row(n, banned.get(n) || undefined))}</div>
        </Panel>
      )}

      <Sheet open={selected != null} onClose={close}
        title={form
          ? <span className="sheet-head"><PixelIcon art={form.icon} size={30} />{form.title}</span>
          : selected && <span className="sheet-head"><PlayerHead name={selected} size={40} />{selected}</span>}>
        {selected && form && (
          <>
            <button type="button" className="chip back" onClick={() => setForm(null)}>‹ {selected}</button>
            <p className="sheet-note">{form.about}</p>
            <BuilderForm key={form.title} b={form} online={p.names} initial={{ p: selected }} onRun={runForm} />
          </>
        )}
        {selected && !form && (
          <>
            <p className="sheet-note">
              {isOnline ? 'Online now' : info ? `Last seen ${ago(info.last)}` : 'Offline'}
              {info && `, ${played(info.secs)} played in this world`}.
              {ops.has(selected) && ' Operator.'}{banned.has(selected) && ' Banned.'}
            </p>
            {isOnline && (
              <>
                <h3 className="sheet-sub">Do something to {selected}</h3>
                <div className="tiles">
                  {PLAYER_BUILDERS.map((b) => (
                    <Tile key={b.title} icon={b.icon} label={b.short} danger={b.risky} onClick={() => setForm(b)} />
                  ))}
                </div>
              </>
            )}
            <h3 className="sheet-sub">Account</h3>
            <div className="tiles four">
              <Tile icon={ICON.key} label="Reset password" onClick={() => { close(); run(`rp!:${selected}`, `Reset ${selected}'s password?`) }} />
              {ops.has(selected)
                ? <Tile icon={ICON.crown} label="Remove op" onClick={() => act(`deop ${selected}`, `Take operator rights from ${selected}?`)} />
                : <Tile icon={ICON.crown} label="Make op"
                  onClick={() => act(`op ${selected}`, `Make ${selected} an operator? Ops can run every command, including stopping the server.`)} />}
              {isOnline && <Tile icon={ICON.boot} label="Kick" onClick={() => { close(); run(`kick:${selected}`, `Kick ${selected}?`) }} />}
              {banned.has(selected)
                ? <Tile icon={ICON.barrier} label="Unban" onClick={() => act(`pardon ${selected}`, `Unban ${selected}?`)} />
                : <Tile icon={ICON.barrier} label="Ban" danger
                  onClick={() => act(`ban ${selected}`, `Ban ${selected}? They can't join until you unban them.`)} />}
            </div>
          </>
        )}
      </Sheet>
    </>
  )
}
