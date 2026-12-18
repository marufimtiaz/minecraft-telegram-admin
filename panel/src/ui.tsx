// The panel's building blocks. Styles live in app.css.
import type { ButtonHTMLAttributes, ReactNode } from 'react'

export function Panel({ title, note, children }: { title?: ReactNode; note?: ReactNode; children: ReactNode }) {
  return (
    <section className="panel raised">
      {title && <h2 className="panel-title">{title}</h2>}
      {children}
      {note && <p className="panel-note">{note}</p>}
    </section>
  )
}

export function Button({ danger, on, className, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { danger?: boolean; on?: boolean }) {
  return <button type="button" className={['btn', danger && 'danger', on && 'on', className].filter(Boolean).join(' ')} {...props} />
}

/** A tappable item row inside a panel, drawn as a sunken inventory slot. */
export function SlotRow({ icon, title, sub, side, onClick }: {
  icon?: ReactNode; title: ReactNode; sub?: ReactNode; side?: ReactNode; onClick?: () => void
}) {
  return (
    <button type="button" className="slot-row sunken" onClick={onClick}>
      {icon}
      <span className="slot-main">
        <span className="slot-title">{title}</span>
        {sub && <span className="slot-sub">{sub}</span>}
      </span>
      {side && <span className="slot-side num">{side}</span>}
    </button>
  )
}

/** A square inventory slot with a pixel icon (or any node) and a short label. on=false draws it unlit. */
export function Tile({ icon, label, sub, on, danger, badge, className, ...props }: ButtonHTMLAttributes<HTMLButtonElement> & {
  icon: string | ReactNode; label: ReactNode; sub?: ReactNode; on?: boolean; danger?: boolean; badge?: ReactNode
}) {
  const cls = ['tile sunken', on === true && 'on', on === false && 'off', danger && 'danger', className].filter(Boolean).join(' ')
  return (
    <button type="button" className={cls} {...props}>
      {typeof icon === 'string' ? <PixelIcon art={icon} size={34} /> : icon}
      <span>{label}</span>
      {sub != null && <small>{sub}</small>}
      {badge && <i className="tile-badge">{badge}</i>}
    </button>
  )
}

/** A row of tabs that switches what a page shows. */
export function Switch<T extends string>({ options, value, onChange, label }: {
  options: readonly (readonly [T, string])[]; value: T; onChange: (v: T) => void; label: string
}) {
  return (
    <div className="switch" role="tablist" aria-label={label}>
      {options.map(([v, text]) => (
        <button key={v} type="button" role="tab" aria-selected={value === v} className={value === v ? 'on' : ''}
          onClick={() => onChange(v)}>{text}</button>
      ))}
    </div>
  )
}

export function Meter({ label, value, pct }: { label: string; value: string; pct: number | null }) {
  const p = Math.max(0, Math.min(100, pct ?? 0))
  return (
    <div className="meter">
      <div className="meter-row"><span>{label}</span><span className="meter-value">{value}</span></div>
      <div className={`meter-bar${p > 85 ? ' high' : ''}`} role="meter" aria-label={label}
        aria-valuenow={Math.round(p)} aria-valuemin={0} aria-valuemax={100}>
        <span style={{ width: `${p}%` }} />
      </div>
    </div>
  )
}

export function Loader({ label = 'Loading' }: { label?: string }) {
  return <span className="loader" role="status" aria-label={label}><i /><i /><i /></span>
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <h2>{title}</h2>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

// ---- pixel art ------------------------------------------------------------------

// colours for multi-colour pixel art; '#' is currentColor and '.' is empty
const PALETTE: Record<string, string> = {
  k: '#1d1d1d', w: '#f4f4f4', s: '#9a9a9a', S: '#5a5a5a', g: '#5d9c2f', G: '#3a6b1c', l: '#8fd14f',
  r: '#d23a2e', R: '#8a1d16', y: '#f7d23b', o: '#e8902c', b: '#3f78e0', c: '#62e0d6', p: '#8e4fd6',
  m: '#c77ef0', n: '#8a5a2b', N: '#5a3716', t: '#e3c48c', e: '#1f7a64',
}

/** Draws a pixel grid: '#' cells in currentColor, letters from PALETTE, '.' empty. */
export function PixelIcon({ art, size = 26 }: { art: string; size?: number }) {
  const rows = art.trim().split('\n').map((r) => r.trim())
  const w = rows[0].length
  return (
    <svg width={size} height={(size * rows.length) / w} viewBox={`0 0 ${w} ${rows.length}`}
      shapeRendering="crispEdges" aria-hidden fill="currentColor" style={{ flex: 'none' }}>
      {rows.flatMap((r, y) => [...r].map((c, x) => (c === '.' ? null
        : <rect key={`${x},${y}`} x={x} y={y} width={1} height={1} fill={c === '#' ? undefined : PALETTE[c]} />)))}
    </svg>
  )
}

const HAIR = ['#3b2416', '#6b4423', '#1c1c1c', '#c8a050', '#8a3b1d', '#4a4a4a']
const SKIN = ['#f1c7a0', '#d9a066', '#a8714a', '#7a4a2c', '#e8b896']
const EYES = ['#2a4fa8', '#3d7a2a', '#4a2f1a', '#222222']

function hash(text: string) {
  let h = 2166136261
  for (const ch of text) h = Math.imul(h ^ ch.charCodeAt(0), 16777619)
  return h >>> 0
}

/** An 8×8 pixel face made from the player's name, so each player looks the same every time. */
export function PlayerHead({ name, size = 36 }: { name: string; size?: number }) {
  const h = hash(name)
  const hair = HAIR[h % HAIR.length]
  const skin = SKIN[(h >>> 4) % SKIN.length]
  const eye = EYES[(h >>> 8) % EYES.length]
  const fringe = (h >>> 12) % 3 // how far the hair comes down the sides
  const px: [number, number, string][] = []
  for (let y = 0; y < 8; y++) {
    for (let x = 0; x < 8; x++) {
      let c = skin
      if (y < 2 || (y === 2 && (x < 1 + fringe || x > 6 - fringe)) || (y === 3 && fringe === 2 && (x === 0 || x === 7))) c = hair
      if (y === 4 && (x === 1 || x === 5)) c = '#ffffff'
      if (y === 4 && (x === 2 || x === 6)) c = eye
      if (y === 6 && x >= 3 && x <= 4) c = '#7a4030'
      px.push([x, y, c])
    }
  }
  return (
    <svg width={size} height={size} viewBox="0 0 8 8" shapeRendering="crispEdges" aria-hidden
      style={{ flex: 'none', boxShadow: '0 0 0 2px #000' }}>
      {px.map(([x, y, c]) => <rect key={`${x},${y}`} x={x} y={y} width={1} height={1} fill={c} />)}
    </svg>
  )
}

export const ICONS = {
  recipes: `
    ............
    .###....###.
    .#..#..#..#.
    .#.#.##.#.#.
    .#..#..#..#.
    .#.#.##.#.#.
    .#..#..#..#.
    .###.##.###.
    ....####....
    ............`,
  console: `
    ############
    #..........#
    #.#........#
    #..#.......#
    #...#......#
    #..#.......#
    #.#..####..#
    #..........#
    ############
    ............`,
  server: `
    ............
    .##########.
    .#........#.
    .#.##.....#.
    .#....###.#.
    .#........#.
    .##########.
    .....##.....
    ...######...
    ............`,
  players: `
    ..########..
    ..########..
    ..#..##..#..
    ..########..
    ..##....##..
    ...######...
    .....##.....
    .##########.
    ############
    ############`,
  backups: `
    ............
    .##########.
    .#........#.
    .#........#.
    .####..####.
    .#...##...#.
    .#........#.
    .#........#.
    .##########.
    ............`,
  worlds: `
    ############
    ############
    ##.##.###.##
    #.#..#.#.#.#
    .#.##.#.#.#.
    #.#..#.#.#.#
    .#.#.#..#.#.
    #.#.#.##.#.#
    .#.#.#.#.#.#
    ############`,
  logs: `
    .#########..
    .#.......##.
    .#.#####.##.
    .#.......##.
    .#.####..##.
    .#.......##.
    .#.#####.##.
    .#.......##.
    .#########..
    ............`,
}
