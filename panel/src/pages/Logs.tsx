import { useEffect, useMemo, useRef, useState } from 'react'
import { useCommand, useLogs } from '../lib/queries'
import { Button, Loader } from '../ui'
import './Logs.css'

const SIZES = [100, 300, 1000]

type Entry = { time: string; source: string; level: string; text: string; kind: string; more: string[] }

const ANSI = /\x1b\[[0-9;]*m|\[\d+(?:;\d+)*m/g
// [10:41:24] [Server thread/INFO]: message
const LINE = /^\[(\d\d:\d\d:\d\d)\] \[([^\]]+?)\/([A-Z]+)\]: ?(.*)$/
// [init] message, from the container's start script
const TAGGED = /^\[([\w-]+)\] (.*)$/
// threads that everyday lines come from; other sources are worth showing
const QUIET = new Set(['Server thread', 'main'])

function kind(level: string, text: string) {
  if (level === 'ERROR' || level === 'FATAL') return 'error'
  if (level === 'WARN') return 'warn'
  if (/^<[\w]{1,16}> /.test(text)) return 'chat'
  if (/ (joined|left) the game$|has (made the advancement|completed the challenge|reached the goal)/.test(text)) return 'event'
  return ''
}

/** Splits the raw log into entries; untimed lines (stack traces, mod lists) attach to the one above. */
function parse(raw: string): Entry[] {
  const out: Entry[] = []
  for (const line of raw.replace(ANSI, '').split('\n')) {
    if (!line.trim()) continue
    const m = LINE.exec(line)
    if (m) {
      const [, time, thread, level, text] = m
      out.push({ time, source: QUIET.has(thread) ? '' : thread, level, text, kind: kind(level, text), more: [] })
      continue
    }
    const t = TAGGED.exec(line)
    if (t) {
      out.push({ time: '', source: t[1], level: '', text: t[2], kind: '', more: [] })
    } else if (out.length && (/^\s/.test(line) || out[out.length - 1].level)) {
      out[out.length - 1].more.push(line)
    } else {
      out.push({ time: '', source: '', level: '', text: line, kind: /^WARNING:/.test(line) ? 'warn' : '', more: [] })
    }
  }
  return out
}

function Message({ e }: { e: Entry }) {
  if (e.kind === 'chat') {
    const [, name, said] = /^<(\w+)> (.*)$/.exec(e.text)!
    return <><span className="log-name">{name}</span> {said}</>
  }
  return <>{e.text}</>
}

/** Lines that belong to the entry above; long runs (mod lists, stack traces) fold away. */
function More({ lines }: { lines: string[] }) {
  const text = lines.map((l) => l.replace(/^\t/, '')).join('\n')
  if (lines.length <= 3) return <span className="log-more">{text}</span>
  return (
    <details className="log-fold">
      <summary>{lines.length} more lines</summary>
      <span className="log-more">{text}</span>
    </details>
  )
}

// commands that stop the server, wipe things or hand out power ask first
const RISKY = /^(stop|ban|ban-ip|op|deop|kill|clear|fill|clone|setblock|reload|save-off|whitelist off)\b/

/** One field for both: "/command" runs on the server console, anything else is said in chat. */
function Console() {
  const command = useCommand()
  const [text, setText] = useState('')
  const [reply, setReply] = useState('')

  async function send(e: React.FormEvent) {
    e.preventDefault()
    const t = text.trim()
    if (!t) return
    const cmd = t.startsWith('/')
      ? t.slice(1)
      : `tellraw @a ${JSON.stringify({ text: `[Server] ${t}`, color: 'yellow' })}`
    const out = await command(cmd, RISKY.test(cmd) ? `Run /${cmd}?` : undefined)
    if (out == null) return
    setText('')
    setReply(t.startsWith('/') ? out || 'Done.' : 'Sent to chat.')
  }

  return (
    <form className="console" onSubmit={send}>
      <div className="console-row">
        <input className="field" value={text} onChange={(e) => setText(e.target.value)}
          placeholder="Chat, or /command" aria-label="Chat message or server command" enterKeyHint="send" />
        <button className="btn" type="submit">Send</button>
      </div>
      {reply && <div className="console-reply">{reply}</div>}
    </form>
  )
}

export function Logs() {
  const [lines, setLines] = useState(100)
  const [live, setLive] = useState(true)
  const [query, setQuery] = useState('')
  const { data, isPending } = useLogs(lines, live)
  const box = useRef<HTMLDivElement>(null)

  const entries = useMemo(() => parse(data?.text ?? ''), [data])
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return entries
    return entries.filter((e) => [e.level, e.source, e.text, ...e.more].join(' ').toLowerCase().includes(q))
  }, [entries, query])

  useEffect(() => {
    if (live && box.current) box.current.scrollTop = box.current.scrollHeight
  }, [shown, live])

  return (
    <div className="logs-page">
      <div className="logs-controls">
        <div className="btn-row" role="group" aria-label="Lines to show">
          {SIZES.map((n) => (
            <Button key={n} on={lines === n} aria-pressed={lines === n} onClick={() => setLines(n)}>{n}</Button>
          ))}
          <Button on={live} aria-pressed={live} onClick={() => setLive(!live)}>Live</Button>
        </div>
        <input className="field" type="search" placeholder="Filter, e.g. joined or WARN" value={query}
          onChange={(e) => setQuery(e.target.value)} aria-label="Filter log lines" />
      </div>
      {isPending ? (
        <div className="center"><Loader /></div>
      ) : (
        <div className="logs" ref={box}>
          {shown.length === 0
            ? <span className="logs-none">{query ? 'No lines match.' : 'The log is empty.'}</span>
            : shown.map((e, i) => (
              <div key={i} className={`log-line ${e.kind}`}>
                <span className="log-time">{e.time}</span>
                <span className="log-text">
                  {e.source && <span className="log-source">{e.source}</span>}
                  <Message e={e} />
                  {e.more.length > 0 && <More lines={e.more} />}
                </span>
              </div>
            ))}
        </div>
      )}
      {query && <div className="logs-count">{shown.length} matching lines</div>}
      <Console />
    </div>
  )
}
