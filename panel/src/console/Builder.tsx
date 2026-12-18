import { useMemo, useState } from 'react'
import { usePlayerList, useRegistries, useServerState } from '../lib/queries'
import { Button } from '../ui'
import { pretty, type Builder, type Field, type ListName, type Values } from './builders'

/** Search box over one of the game's lists; free text still works if the list hasn't loaded. */
function Picker({ list, value, onChange }: { list: ListName; value: string; onChange: (v: string) => void }) {
  const { data, isPending, error } = useRegistries()
  const [query, setQuery] = useState('')
  const matches = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean)
    return (data?.[list] ?? []).filter((id) => words.every((w) => id.includes(w))).slice(0, 40)
  }, [data, list, query])

  return (
    <div className="picker">
      <input className="field" value={query} onChange={(e) => setQuery(e.target.value)}
        placeholder={value ? `${pretty(value)} (search to change)` : 'Search…'} aria-label="Search" />
      {isPending && <div className="picker-note">Loading the game's list. The first time after an update takes about 20 seconds.</div>}
      {error && (
        <div className="picker-note">
          {error.message}{' '}
          <button type="button" className="chip" onClick={() => onChange(query.trim().replace(/ /g, '_'))}>Use “{query}”</button>
        </div>
      )}
      {(query || !value) && matches.length > 0 && (
        <div className="picker-list">
          {matches.map((id) => (
            <button key={id} type="button" className={id === value ? 'on' : ''} onClick={() => { onChange(id); setQuery('') }}>
              {pretty(id)} <span>{id}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function Players({ value, all, onChange }: { value: string; all?: boolean; onChange: (v: string) => void }) {
  const { data } = usePlayerList()
  const { data: state } = useServerState()
  const online = new Set(state?.status.players?.names ?? [])
  const names = [...online, ...(data?.known ?? []).map((k) => k.name).filter((n) => !online.has(n))]
  return (
    <div className="chips">
      {all && <button type="button" className={`chip ${value === '@a' ? 'on' : ''}`} onClick={() => onChange('@a')}>Everyone</button>}
      {names.map((n) => (
        <button key={n} type="button" className={`chip ${value === n ? 'on' : ''}`} onClick={() => onChange(n)}>
          {n}{online.has(n) ? '' : ' (offline)'}
        </button>
      ))}
      <input className="field chip-field" value={value === '@a' || names.includes(value) ? '' : value}
        onChange={(e) => onChange(e.target.value.trim())} placeholder="or type a name" aria-label="Player name" />
    </div>
  )
}

function Input({ f, value, set }: { f: Field; value: string; set: (v: string) => void }) {
  switch (f.kind) {
    case 'player': return <Players value={value} all={f.all} onChange={set} />
    case 'pick': return <Picker list={f.list} value={value} onChange={set} />
    case 'number':
      return <input className="field" type="number" inputMode="numeric" min={f.min} max={f.max} value={value}
        onChange={(e) => set(e.target.value)} />
    case 'text': return <input className="field" value={value} placeholder={f.placeholder} onChange={(e) => set(e.target.value)} />
    case 'toggle':
      return <Button on={value === 'true'} aria-pressed={value === 'true'} onClick={() => set(String(value !== 'true'))}>
        {value === 'true' ? 'Yes' : 'No'}
      </Button>
    case 'choice':
      return (
        <div className="btn-row">
          {f.options.map(([v, label]) => <Button key={v} on={value === v} onClick={() => set(v)}>{label}</Button>)}
        </div>
      )
  }
}

/** A builder's form, the command it makes (so you learn it), and buttons to run or edit it. */
export function BuilderForm({ b, onRun, onEdit }: { b: Builder; onRun: (cmds: string[]) => void; onEdit: (cmd: string) => void }) {
  const [v, setV] = useState<Values>(() => Object.fromEntries(b.fields.map((f) => [f.key, f.def ?? ''])))
  const missing = b.fields.some((f) => !f.optional && !v[f.key] && f.kind !== 'toggle')
  const cmds = missing ? [] : b.build(v)

  return (
    <div className="builder">
      <p className="sheet-note">{b.about}</p>
      {b.fields.map((f) => (
        <label key={f.key} className={`builder-field ${f.kind === 'toggle' ? 'inline' : ''}`}>
          <span className="builder-label">{f.label}</span>
          <Input f={f} value={v[f.key]} set={(x) => setV((old) => ({ ...old, [f.key]: x }))} />
        </label>
      ))}
      <div className="cmd-out builder-preview" aria-live="polite">
        {missing ? 'Fill in the fields to see the command.'
          : cmds.length > 1 && new Set(cmds).size === 1 ? `/${cmds[0]}\n(${cmds.length} times)`
          : cmds.map((c) => `/${c}`).join('\n')}
      </div>
      <div className="btn-row">
        <Button disabled={missing} onClick={() => onEdit(cmds[cmds.length - 1])}>Edit first</Button>
        <Button disabled={missing} danger={b.risky} onClick={() => onRun(cmds)}>Run</Button>
      </div>
    </div>
  )
}
