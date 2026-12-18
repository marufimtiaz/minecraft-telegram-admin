import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useJob } from '../lib/queries'
import { notify } from '../lib/telegram'
import { Loader } from '../ui'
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
      <div className="jobcard raised" role="status" aria-live="polite">
        <Loader label="Working" />
        <div className="jobcard-text">
          <div className="jobcard-title">{job.title}</div>
          <div className="jobcard-step">{job.step ? `${job.step}…` : 'Starting…'}</div>
        </div>
        <span className="jobcard-time">{elapsed(job.started)}</span>
      </div>
    )
  }
  // finished: only announce results of actions started in this session
  if (job.finished && Date.now() / 1000 - job.finished > 120) return null
  return <Result key={job.id} ok={!!job.ok} title={job.ok ? job.done_title : `${job.title} failed`}
    text={plain(job.result)} onClose={() => setDismissed(job.id)} />
}

/** The finished action's outcome; tap to dismiss, or it goes away on its own. */
function Result({ ok, title, text, onClose }: { ok: boolean; title: string; text: string; onClose: () => void }) {
  const close = useRef(onClose)
  useEffect(() => { close.current = onClose })
  useEffect(() => {
    const t = setTimeout(() => close.current(), ok ? 6000 : 15000)
    return () => clearTimeout(t)
  }, [ok])
  return (
    <div className="jobcard jobcard-result raised" role="status" aria-live="polite" onClick={onClose}>
      <span className={`jobcard-mark ${ok ? 'ok' : 'bad'}`} />
      <div className="jobcard-text">
        <div className="jobcard-title">{title}</div>
        <div className="jobcard-step">{text}</div>
      </div>
    </div>
  )
}
