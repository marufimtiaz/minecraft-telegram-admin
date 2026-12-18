import type { Sample } from '../lib/api'
import { formatHour } from '../lib/time'
import './PlayersChart.css'

const HOURS = 24

/** Peak players per hour over the last 24 hours, as a bar chart. */
export function PlayersChart({ history, now = Date.now() / 1000 }: { history: Sample[]; now?: number }) {
  const hourStart = Math.floor(now / 3600) * 3600
  const peaks: (number | null)[] = Array(HOURS).fill(null)
  for (const [t, , , players] of history) {
    const slot = HOURS - 1 - Math.floor((hourStart + 3600 - t) / 3600)
    if (slot >= 0 && slot < HOURS && players != null) peaks[slot] = Math.max(peaks[slot] ?? 0, players)
  }
  const known = peaks.filter((p): p is number => p != null)
  const max = Math.max(4, ...known)
  const peak = known.length ? Math.max(...known) : null
  const peakSlot = peak ? peaks.lastIndexOf(peak) : -1
  const slotTime = (i: number) => hourStart - (HOURS - 1 - i) * 3600

  if (!known.length) {
    return <div className="chart-empty">No data yet. The chart fills in as the bot records player counts.</div>
  }
  return (
    <figure className="chart" aria-label={`Peak players per hour. Highest: ${peak}.`}>
      <div className="chart-summary">
        <span className="chart-big">{peak}</span>
        <span className="chart-note">
          {peak ? `peak, at ${formatHour(slotTime(peakSlot))}` : 'nobody played in the last 24 hours'}
        </span>
      </div>
      <div className="chart-plot">
        <div className="chart-grid" aria-hidden>
          <span>{max}</span>
          <span>{Math.round(max / 2)}</span>
          <span>0</span>
        </div>
        <div className="chart-bars sunken">
          {peaks.map((p, i) => (
            <div
              key={i}
              className={'chart-bar' + (i === HOURS - 1 ? ' now' : '') + (p == null ? ' none' : '')}
              style={{ height: p ? `${(p / max) * 100}%` : undefined }}
              title={p == null ? 'no data' : `${formatHour(slotTime(i))}: ${p}`}
            />
          ))}
        </div>
      </div>
      <div className="chart-axis" aria-hidden>
        {[0, 6, 12, 18].map((i) => (
          <span key={i} style={{ left: `${(i / HOURS) * 100}%` }}>{formatHour(slotTime(i))}</span>
        ))}
        <span className="end">now</span>
      </div>
    </figure>
  )
}
