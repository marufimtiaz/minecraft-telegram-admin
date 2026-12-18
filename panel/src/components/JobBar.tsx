import { Snackbar, Spinner } from '@telegram-apps/telegram-ui'
import { useQueryClient } from '@tanstack/react-query'
import { CircleAlert, CircleCheck } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useJob } from '../lib/queries'
import { notify } from '../lib/telegram'
import './JobBar.css'

function elapsed(since: number) {
  const s = Math.max(0, Math.round(Date.now() / 1000 - since))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

/** Results are written for chat; drop their leading emoji here. */
const plain = (text: string | null) => text?.replace(/^\p{Extended_Pictographic}\uFE0F?\s*/u, '') ?? ''

/** Live progress for the running action, then its result as a snackbar. */
export function JobBar() {
  const { data: job } = useJob()
  const qc = useQueryClient()
  const [, tick] = useState(0)
  const [dismissed, setDismissed] = useState<number | null>(null)
  const wasRunning = useRef<number | null>(null)

  useEffect(() => {
    if (!job) return
    if (!job.done) {
      wasRunning.current = job.id
      const t = setInterval(() => tick((n) => n + 1), 1000)
      return () => clearInterval(t)
    }
    if (wasRunning.current === job.id || job.id === -1) {
      wasRunning.current = null
      notify(job.ok ? 'success' : 'error')
      qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== 'job' })
    }
  }, [job, qc])

  if (!job || dismissed === job.id) return null
  if (!job.done) {
    return (
      <div className="jobbar" role="status" aria-live="polite">
        <Spinner size="s" />
        <div className="jobbar-text">
          <div className="jobbar-title">{job.title}</div>
          <div className="jobbar-step">{job.step ? `${job.step}…` : 'Starting…'}</div>
        </div>
        <span className="jobbar-time">{elapsed(job.started)}</span>
      </div>
    )
  }
  // finished: only announce results of actions started in this session
  if (job.finished && Date.now() / 1000 - job.finished > 120) return null
  return (
    <Snackbar
      className="jobbar-result"
      before={job.ok ? <CircleCheck color="var(--tgui--green)" /> : <CircleAlert color="var(--tgui--destructive_text_color)" />}
      description={<span className="jobbar-result-text">{plain(job.result)}</span>}
      duration={job.ok ? 6000 : 15000}
      onClose={() => setDismissed(job.id)}
    >
      {job.ok ? job.done_title : `${job.title} failed`}
    </Snackbar>
  )
}
