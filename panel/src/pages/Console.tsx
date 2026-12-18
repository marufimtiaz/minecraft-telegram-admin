import { useQuery } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { Sheet } from '../components/Sheet'
import { BuilderForm } from '../console/Builder'
import { BUILDERS, type Builder, type ListName } from '../console/builders'
import { api } from '../lib/api'
import { useCommand, useRegistries } from '../lib/queries'
import { confirm } from '../lib/telegram'
import { PixelIcon, Switch, Tile } from '../ui'
import { Logs } from './Logs'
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

type Entry = { cmd: string; out: string; chat?: boolean }

const VIEWS = [['commands', 'Commands'], ['log', 'Log']] as const
export type ConsoleView = (typeof VIEWS)[number][0]

export function Console({ names, view, onView }: { names: string[]; view: ConsoleView; onView: (v: ConsoleView) => void }) {
  const command = useCommand()
  const [mode, setMode] = useState<'command' | 'chat'>('command')
  const [text, setText] = useState('')
  const [history, setHistory] = useState<Entry[]>([])
  const [group, setGroup] = useState('All')
  const [open, setOpen] = useState<Builder | null>(null)
  const input = useRef<HTMLInputElement>(null)
  const top = useRef<HTMLDivElement>(null)
  useRegistries() // start loading the game's lists early

  function edit(cmd: string) {
    setOpen(null)
    setMode('command')
    setText(cmd)
    top.current?.scrollIntoView({ behavior: 'smooth' })
    input.current?.focus()
  }

  async function runAll(cmds: string[], ask: boolean) {
    if (ask && !(await confirm(cmds.length > 1 ? `Run ${cmds.length} commands?\n/${cmds[0]}` : `Run /${cmds[0]}?`))) return false
    setOpen(null)
    const done: Entry[] = []
    for (const c of cmds) done.push({ cmd: c, out: (await command(c)) || 'Done.' })
    setHistory((h) => [...h, ...done].slice(-20))
    top.current?.scrollIntoView({ behavior: 'smooth' })
    return true
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    const t = text.trim()
    if (!t) return
    if (mode === 'chat') {
      await command(`tellraw @a ${JSON.stringify({ text: `[Server] ${t}`, color: 'yellow' })}`)
      setHistory((h) => [...h, { cmd: t, out: '', chat: true }].slice(-20))
      setText('')
      return
    }
    const c = t.replace(/^\//, '')
    if (await runAll([c], RISKY.test(c))) setText('')
  }

  if (view === 'log') return <><Switch options={VIEWS} value={view} onChange={onView} label="Console" /><Logs /></>

  const groups = ['All', ...new Set(BUILDERS.map((b) => b.group))]
  const shown = BUILDERS.filter((b) => group === 'All' || b.group === group)
  return (
    <>
      <div ref={top} />
      <Switch options={VIEWS} value={view} onChange={onView} label="Console" />
      <section className="panel raised console">
        <div className="console-tabs" role="tablist">
          {(['command', 'chat'] as const).map((m) => (
            <button key={m} type="button" role="tab" aria-selected={mode === m} className={mode === m ? 'on' : ''}
              onClick={() => { setMode(m); input.current?.focus() }}>
              {m === 'command' ? 'Command' : 'Chat'}
            </button>
          ))}
        </div>
        {history.length > 0 && (
          <div className="chatlog" aria-live="polite">
            {history.map((h, i) => h.chat
              ? <div key={i} className="chatlog-say">[Server] {h.cmd}</div>
              : (
                <button key={i} type="button" className="chatlog-cmd" onClick={() => edit(h.cmd)} title="Tap to run again">
                  <span>/{h.cmd}</span>{h.out}
                </button>
              ))}
          </div>
        )}
        <form className="cmd" onSubmit={submit}>
          <div className="cmd-row">
            {mode === 'command' && <span className="cmd-slash" aria-hidden>/</span>}
            <input ref={input} className="field" value={text}
              onChange={(e) => setText(mode === 'command' ? e.target.value.replace(/^\//, '') : e.target.value)}
              placeholder={mode === 'command' ? 'type a command, e.g. time set day' : 'Message everyone'}
              aria-label={mode === 'command' ? 'Server command' : 'Chat message'} autoCapitalize={mode === 'command' ? 'off' : 'sentences'}
              autoCorrect={mode === 'command' ? 'off' : 'on'} spellCheck={mode === 'chat'} enterKeyHint={mode === 'command' ? 'go' : 'send'} />
            <button className="btn" type="submit">{mode === 'command' ? 'Run' : 'Send'}</button>
          </div>
          {mode === 'command' && <Suggestions text={text} names={names} onPick={(t) => { setText(t); input.current?.focus() }} />}
        </form>
      </section>

      <section className="panel raised">
        <h2 className="panel-title">Quick commands</h2>
        <div className="group-chips" role="tablist">
          {groups.map((g) => (
            <button key={g} type="button" role="tab" aria-selected={group === g} className={`chip ${group === g ? 'on' : ''}`}
              onClick={() => setGroup(g)}>{g}</button>
          ))}
        </div>
        <div className="tiles">
          {shown.map((b) => (
            <Tile key={b.title} icon={b.icon} label={b.short} danger={b.risky} onClick={() => setOpen(b)} />
          ))}
        </div>
      </section>

      <Sheet open={open != null} onClose={() => setOpen(null)}
        title={open && <span className="sheet-head"><PixelIcon art={open.icon} size={30} />{open.title}</span>}>
        {open && <p className="sheet-note">{open.about}</p>}
        {open && <BuilderForm key={open.title} b={open} online={names} onRun={(c) => runAll(c, !!open.risky)} onEdit={edit} />}
      </Sheet>
    </>
  )
}
