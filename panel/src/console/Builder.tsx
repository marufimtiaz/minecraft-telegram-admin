import { useMemo, useState } from 'react'
import { usePlayerList, useRegistries } from '../lib/queries'
import { Button, PlayerHead } from '../ui'
import { COMMON, pretty, type Builder, type Field, type ListName, type Values } from './builders'

/** The chosen value as a slot, one-tap common choices, and a search over the game's whole list. */
function Picker({ list, value, optional, onChange }: { list: ListName; value: string; optional?: boolean; onChange: (v: string) => void }) {
  const { data, isPending, error } = useRegistries()
  const [query, setQuery] = useState('')
  const all = data?.[list]
  const matches = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean)
    return words.length && all ? all.filter((id) => words.every((w) => id.includes(w))).slice(0, 50) : []
  }, [all, query])
  const pick = (id: string) => { onChange(id); setQuery('') }

  return (
    <div className="picker">
      <div className="picker-chips">
        {optional && <button type="button" className={`chip ${!value ? 'on' : ''}`} onClick={() => pick('')}>Everything</button>}
        {COMMON[list].map((id) => (
          <button key={id} type="button" className={`chip ${value === id ? 'on' : ''}`} onClick={() => pick(id)}>{pretty(id)}</button>
        ))}
        {value && !COMMON[list].includes(value) && <button type="button" className="chip on">{pretty(value)}</button>}
      </div>
      <input className="field picker-search" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
        placeholder={isPending ? 'Loading the full list…' : `Search all ${all?.length ?? ''} ${list}`} aria-label={`Search ${list}`} />
      {error && <div className="picker-note">Couldn't load the list: {error.message}</div>}
      {query && (
        <div className="picker-list">
          {matches.map((id) => (
            <button key={id} type="button" className={id === value ? 'on' : ''} onClick={() => pick(id)}>
              {pretty(id)} <span>{id}</span>
            </button>
          ))}
          {matches.length === 0 && (
            <button type="button" onClick={() => pick(query.trim().toLowerCase().replace(/\s+/g, '_'))}>
              Use “{query.trim()}” as typed <span>not in the list</span>
            </button>
          )}
        </div>
      )}
    </div>
  )
}

/** Player heads to tap; everyone and offline players too, or type any name. */
function Players({ value, all, online, onChange }: { value: string; all?: boolean; online: string[]; onChange: (v: string) => void }) {
  const { data } = usePlayerList()
  const [typing, setTyping] = useState(false)
  const offline = (data?.known ?? []).map((k) => k.name).filter((n) => !online.includes(n))
  const chip = (name: string, label = name, dim = false) => (
    <button key={name} type="button" className={`chip player-chip ${value === name ? 'on' : ''} ${dim ? 'dim' : ''}`}
      onClick={() => { onChange(name); setTyping(false) }}>
      {name !== '@a' && <PlayerHead name={name} size={18} />}{label}
    </button>
  )
  return (
    <div className="picker">
      <div className="picker-chips">
        {all && chip('@a', 'Everyone')}
        {online.map((n) => chip(n))}
        {offline.map((n) => chip(n, n, true))}
        <button type="button" className={`chip ${typing ? 'on' : ''}`} onClick={() => setTyping(true)}>Other…</button>
      </div>
      {typing && <input className="field" autoFocus value={value} onChange={(e) => onChange(e.target.value.trim())}
        placeholder="Player name" aria-label="Player name" autoCapitalize="off" />}
      {online.length === 0 && !all && <div className="picker-note">Nobody is online. Offline players can't be targeted by most commands.</div>}
    </div>
  )
}

function Stepper({ f, value, set }: { f: Extract<Field, { kind: 'number' }>; value: string; set: (v: string) => void }) {
  const n = Number(value) || 0
  const clamp = (x: number) => String(Math.min(f.max, Math.max(f.min, x)))
  return (
    <div className="stepper">
      <Button aria-label="Less" onClick={() => set(clamp(n - 1))}>−</Button>
      <input className="field" type="number" inputMode="numeric" value={value} onChange={(e) => set(e.target.value)}
        onBlur={() => set(clamp(n))} aria-label={f.label} />
      <Button aria-label="More" onClick={() => set(clamp(n + 1))}>+</Button>
      {f.presets?.map((p) => (
        <button key={p} type="button" className={`chip ${n === p ? 'on' : ''}`} onClick={() => set(String(p))}>{p}</button>
      ))}
    </div>
  )
}

function Input({ f, value, set, online }: { f: Field; value: string; set: (v: string) => void; online: string[] }) {
  switch (f.kind) {
    case 'player': return <Players value={value} all={f.all} online={online} onChange={set} />
    case 'pick': return <Picker list={f.list} value={value} optional={f.optional} onChange={set} />
    case 'number': return <Stepper f={f} value={value} set={set} />
    case 'text': return <input className="field" value={value} placeholder={f.placeholder} onChange={(e) => set(e.target.value)} />
    case 'toggle':
      return <button type="button" className={`toggle ${value === 'true' ? 'on' : ''}`} aria-pressed={value === 'true'}
        onClick={() => set(String(value !== 'true'))}>{value === 'true' ? 'On' : 'Off'}</button>
    case 'choice':
      return (
        <div className="btn-row">
          {f.options.map(([v, label]) => <Button key={v} on={value === v} aria-pressed={value === v} onClick={() => set(v)}>{label}</Button>)}
        </div>
      )
  }
}

/** A builder's form with the command it makes always in view at the bottom. */
export function BuilderForm({ b, online, onRun, onEdit, initial }: {
  b: Builder; online: string[]; onRun: (cmds: string[]) => void; onEdit?: (cmd: string) => void; initial?: Values
}) {
  const [v, setV] = useState<Values>(() => ({
    ...Object.fromEntries(b.fields.map((f) => [f.key, f.def ?? (f.kind === 'player' ? online[0] ?? (f.all ? '@a' : '') : '')])),
    ...initial,
  }))
  const missing = b.fields.find((f) => !f.optional && !v[f.key] && f.kind !== 'toggle')
  const cmds = missing ? [] : b.build(v)
  const same = cmds.length > 1 && new Set(cmds).size === 1

  return (
    <div className="builder">
      {b.fields.filter((f) => !f.showIf || f.showIf(v)).map((f) => (
        <div key={f.key} className={`builder-field ${f.kind === 'toggle' ? 'inline' : ''}`}>
          <span className="builder-label">{f.label}{f.optional && f.kind !== 'pick' ? <small> optional</small> : null}</span>
          <Input f={f} value={v[f.key]} online={online} set={(x) => setV((old) => ({ ...old, [f.key]: x }))} />
        </div>
      ))}
      <div className="builder-footer">
        <div className="builder-preview" aria-live="polite">
          {missing ? <span className="builder-missing">Choose {missing.label.toLowerCase()}</span>
            : same ? <>/{cmds[0]} <span className="builder-times">×{cmds.length}</span></>
            : cmds.map((c) => <div key={c}>/{c}</div>)}
        </div>
        <div className="builder-actions">
          {onEdit && <Button disabled={!!missing} onClick={() => onEdit(cmds[cmds.length - 1])}>Edit</Button>}
          <Button disabled={!!missing} danger={b.risky} on={!b.risky} onClick={() => onRun(cmds)}>{b.risky ? "Run (asks first)" : "Run"}</Button>
        </div>
      </div>
    </div>
  )
}
