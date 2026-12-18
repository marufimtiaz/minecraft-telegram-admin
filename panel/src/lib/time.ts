const dateTime = new Intl.DateTimeFormat(undefined, {
  weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit',
})
const hourOnly = new Intl.DateTimeFormat(undefined, { hour: 'numeric' })

export const formatWhen = (unix: number) => dateTime.format(unix * 1000)
export const formatHour = (unix: number) => hourOnly.format(unix * 1000)

export function ago(unix: number, now = Date.now() / 1000): string {
  const s = Math.max(0, now - unix)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  if (s < 2 * 86400) return 'yesterday'
  return `${Math.floor(s / 86400)} days ago`
}

/** "Up 3 hours (healthy)" -> "up 3 hours" */
export function uptime(detail: string): string | null {
  const m = /^Up ([^(]+)/.exec(detail)
  return m ? `up ${m[1].trim()}` : null
}
