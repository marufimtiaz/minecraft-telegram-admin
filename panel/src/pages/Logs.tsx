import { Input, List, Section, SegmentedControl, Spinner, Switch, Cell } from '@telegram-apps/telegram-ui'
import { Search } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useLogs } from '../lib/queries'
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
    <List>
      <SegmentedControl>
        {SIZES.map((n) => (
          <SegmentedControl.Item key={n} selected={lines === n} onClick={() => setLines(n)}>
            {n} lines
          </SegmentedControl.Item>
        ))}
      </SegmentedControl>
      <Section>
        <Input before={<Search size={18} />} placeholder="Filter, e.g. joined or WARN" value={query}
          onChange={(e) => setQuery(e.target.value)} />
        <Cell after={<Switch checked={live} onChange={(e) => setLive(e.target.checked)} />}
          subtitle="Updates every 5 seconds">
          Live
        </Cell>
      </Section>
      <Section footer={query ? `${shown.length} matching lines` : undefined}>
        {isPending ? (
          <div className="center"><Spinner size="m" /></div>
        ) : (
          <pre className="logs" ref={box}>
            {shown.length === 0 ? <span className="muted">No lines match.</span> : shown.map((l, i) => (
              <div key={i} className={`log-line ${level(l)}`}>{l}</div>
            ))}
          </pre>
        )}
      </Section>
    </List>
  )
}
