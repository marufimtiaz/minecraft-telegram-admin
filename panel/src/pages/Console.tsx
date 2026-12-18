import { useQuery } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { Sheet } from '../components/Sheet'
import { BuilderForm } from '../console/Builder'
import { BUILDERS, type Builder, type ListName } from '../console/builders'
import { api } from '../lib/api'
import { useCommand, useRegistries } from '../lib/queries'
import { confirm } from '../lib/telegram'
import { Button, Panel, SlotRow } from '../ui'
import './Console.css'

// commands that stop the server, wipe things or hand out power ask first
const RISKY = /^(stop|ban|ban-ip|op|deop|kill|clear|fill|clone|setblock|reload|save-off|whitelist off|worldborder)\b/

// what the game's usage text calls an argument -> the list to suggest from
const ARG_LISTS: Record<string, ListName> = {
  item: 'items', block: 'blocks', entity: 'mobs', effect: 'effects', enchantment: 'enchantments',
  structure: 'structures', biome: 'biomes',
}
const PLAYER_ARGS = new Set(['targets', 'target', 'player', 'destination'])
const FIXED: Record<string, string[]> = {
  gamemode: ['survival', 'creative', 'adventure', 'spectator'],
  difficulty: ['peaceful', 'easy', 'normal', 'hard'],
}

/** The server's own `/help` output, one usage per entry, e.g. "/give <targets> <item> [<count>]". */
const splitUsages = (text: string) => text.split(/(?=\/[a-z])/).map((u) => u.trim()).filter((u) => u.startsWith('/'))

const useHelp = (topic: string) =>
  useQuery({
    queryKey: ['help', topic],
    queryFn: () => api<{ output: string }>('/api/command', { command: topic ? `help ${topic}` : 'help' }),
    select: (d) => splitUsages(d.output),
    staleTime: Infinity,
  })

/** Values that fit the word being typed, worked out from the usage text: "/give <targets> <item>". */
function argValues(forms: string[], words: string[], names: string[], reg?: Record<ListName, string[]>): string[] {
  const i = words.length - 1
  const partial = words[i].toLowerCase()
  const out = new Set<string>()
  for (const form of forms) {
    const parts = form.slice(1).split(' ')
    // literal words typed so far must match this form
    if (!parts.slice(0, i).every((p, j) => p.startsWith('<') || p.startsWith('[') || p.includes('|') || p === words[j])) continue
    const p = parts[i]
    if (!p) continue
    const name = p.replace(/[[\]<>()]/g, '')
    if (name.includes('|')) name.split('|').filter((x) => !x.startsWith('<')).forEach((x) => out.add(x))
    else if (PLAYER_ARGS.has(name)) [...names, '@a', '@p', '@r'].forEach((x) => out.add(x))
    else if (ARG_LISTS[name]) reg?.[ARG_LISTS[name]].forEach((x) => out.add(x))
    else if (FIXED[name]) FIXED[name].forEach((x) => out.add(x))
    else if (!p.startsWith('<') && !p.startsWith('[')) out.add(p)
  }
  return [...out].filter((x) => x.toLowerCase().includes(partial)).slice(0, 12)
}

function Suggestions({ text, names, onPick }: { text: string; names: string[]; onPick: (t: string) => void }) {
  const words = text.split(' ')
  const typingArgs = words.length > 1
  const all = useHelp('')
  // help for the literal words typed so far, e.g. "effect give" -> only the give form
  const topic = typingArgs ? words.slice(0, -1).filter((w) => /^[a-z_-]+$/.test(w)).join(' ') : ''
  const forms = useHelp(typingArgs ? topic || words[0] : '')
  const fallback = useHelp(typingArgs ? words[0] : '')
  const { data: reg } = useRegistries()
  if (!text) return null

  if (!typingArgs) {
    const list = (all.data ?? []).filter((u) => u.slice(1).startsWith(words[0])).slice(0, 8)
    return list.length ? (
      <ul className="hints" aria-label="Matching commands">
        {list.map((u) => <li key={u}><button type="button" onClick={() => onPick(`${u.slice(1).split(' ')[0]} `)}>{u}</button></li>)}
      </ul>
    ) : null
  }
  const usage = (forms.data?.length ? forms.data : fallback.data) ?? []
  const values = argValues(usage, words, names, reg)
  return (
    <div className="hints" aria-label="How to write it">
      {usage.slice(0, 4).map((u) => <div key={u} className="hint-usage">{u}</div>)}
      {values.length > 0 && (
        <div className="hint-values">
          {values.map((x) => (
            <button key={x} type="button" className="chip" onClick={() => onPick(`${[...words.slice(0, -1), x].join(' ')} `)}>
              {x.startsWith('@') ? { '@a': 'everyone', '@p': 'nearest', '@r': 'random' }[x] ?? x : x}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

export function Console({ names }: { names: string[] }) {
  const command = useCommand()
  const [cmd, setCmd] = useState('')
  const [chat, setChat] = useState('')
  const [history, setHistory] = useState<{ cmd: string; out: string }[]>([])
  const [open, setOpen] = useState<Builder | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const top = useRef<HTMLDivElement>(null)
  useRegistries() // start loading the game's lists early

  function edit(text: string) {
    setOpen(null)
    setCmd(text)
    top.current?.scrollIntoView({ behavior: 'smooth' })
    input.current?.focus()
  }

  async function runAll(cmds: string[], ask: boolean) {
    if (ask && !(await confirm(cmds.length > 1 ? `Run ${cmds.length} commands?\n/${cmds[0]}` : `Run /${cmds[0]}?`))) return
    setOpen(null)
    const results: { cmd: string; out: string }[] = []
    for (const c of cmds) results.push({ cmd: c, out: (await command(c)) || 'Done.' })
    setHistory((h) => [...results.reverse(), ...h].slice(0, 12))
    top.current?.scrollIntoView({ behavior: 'smooth' })
  }

  async function run(e: FormEvent) {
    e.preventDefault()
    const c = cmd.trim().replace(/^\//, '')
    if (!c) return
    await runAll([c], RISKY.test(c))
    setCmd('')
  }

  async function say(e: FormEvent) {
    e.preventDefault()
    const t = chat.trim()
    if (!t) return
    await command(`tellraw @a ${JSON.stringify({ text: `[Server] ${t}`, color: 'yellow' })}`)
    setChat('')
  }

  const groups = [...new Set(BUILDERS.map((b) => b.group))]
  return (
    <>
      <div ref={top} />
      <Panel title="Run a command" note="Type to see matching commands, how to write them, and values that fit.">
        <form className="cmd" onSubmit={run}>
          <div className="cmd-row">
            <span className="cmd-slash" aria-hidden>/</span>
            <input ref={input} className="field" value={cmd} onChange={(e) => setCmd(e.target.value.replace(/^\//, ''))}
              placeholder="give @a diamond 3" aria-label="Server command" autoCapitalize="off" autoCorrect="off"
              spellCheck={false} enterKeyHint="go" />
            <button className="btn" type="submit">Run</button>
          </div>
          <Suggestions text={cmd} names={names} onPick={(t) => { setCmd(t); input.current?.focus() }} />
        </form>
        {history.length > 0 && (
          <div className="cmd-out">
            {history.map((h, i) => <div key={i}><span className="cmd-echo">/{h.cmd}</span>{'\n'}{h.out}</div>)}
          </div>
        )}
      </Panel>

      <Panel title="Say in chat" note="Every player sees it in yellow, from [Server].">
        <form className="cmd-row" onSubmit={say}>
          <input className="field" value={chat} onChange={(e) => setChat(e.target.value)} placeholder="Server restarts in 5 minutes"
            aria-label="Chat message" enterKeyHint="send" />
          <Button type="submit">Send</Button>
        </form>
      </Panel>

      {groups.map((g) => (
        <Panel key={g} title={g}>
          <div className="slots">
            {BUILDERS.filter((b) => b.group === g).map((b) => (
              <SlotRow key={b.title} title={b.title} sub={b.about} onClick={() => setOpen(b)} />
            ))}
          </div>
        </Panel>
      ))}

      <Sheet open={open != null} onClose={() => setOpen(null)} title={open?.title}>
        {open && <BuilderForm key={open.title} b={open} onRun={(c) => runAll(c, !!open.risky)} onEdit={edit} />}
      </Sheet>
    </>
  )
}


