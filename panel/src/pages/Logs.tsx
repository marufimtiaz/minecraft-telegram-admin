import { useEffect, useMemo, useRef, useState } from 'react'
import { useLogs } from '../lib/queries'
import { Button, Loader } from '../ui'
import './Logs.css'

const SIZES = [100, 300, 1000]

function level(line: string) {
  if (/\/(ERROR|FATAL)\]/.test(line)) return 'error'
  if (/\/WARN\]/.test(line)) return 'warn'
  if (/joined the game|left the game/.test(line)) return 'event'
  return ''
}

export function Logs() {
  const [lines, setLines] = useState(100)
  const [live, setLive] = useState(true)
  const [query, setQuery] = useState('')
  const { data, isPending } = useLogs(lines, live)
  const box = useRef<HTMLPreElement>(null)

  const shown = useMemo(() => {
    const all = (data?.text ?? '').split('\n').filter(Boolean)
    const q = query.trim().toLowerCase()
    return q ? all.filter((l) => l.toLowerCase().includes(q)) : all
  }, [data, query])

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
        <pre className="logs" ref={box}>
          {shown.length === 0
            ? <span className="logs-none">{query ? 'No lines match.' : 'The log is empty.'}</span>
            : shown.map((l, i) => <div key={i} className={`log-line ${level(l)}`}>{l}</div>)}
        </pre>
      )}
      {query && <div className="logs-count">{shown.length} matching lines</div>}
    </div>
  )
}
