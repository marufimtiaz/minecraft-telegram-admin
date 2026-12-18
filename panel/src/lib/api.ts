import { initData } from './telegram'

export type Players = { online: number; max: number; names: string[] }
export type ServerStatus = { state: string; detail: string; players: Players | null; error: string | null }
export type Job = {
  id: number
  title: string
  done_title: string
  data: string
  step: string | null
  started: number
  finished?: number
  done: boolean
  ok: boolean | null
  result: string | null
}
/** [unix time, cpu %, memory GiB, players online] */
export type Sample = [number, number | null, number | null, number | null]
export type ServerState = {
  name: string
  address: string | null
  status: ServerStatus
  version: string | null
  load: {
    cpu: number | null
    cores: number
    mem: number | null
    mem_limit: number | null
    disk: { free_gb: number; total_gb: number } | null
  }
  tick: { tps: number; mspt: number; rate: number; note: string } | null
  history: Sample[]
  job: Job | null
  busy: boolean
}
export type Backup = { name: string; unix: number | null; mb: number | null }
export type World = { name: string; label: string; unix: number; mb: number }
export type Worlds = { live_mb: number; worlds: World[] }
export type UpdateCheck = { current: string; target: string | null; error: string | null }

export type KnownPlayer = { name: string; first: number; last: number; secs: number }
export type PlayerList = { known: KnownPlayer[]; ops: string[]; banned: { name: string; reason: string }[] }
export type Game = { difficulty: string; rules: Record<string, string> }

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export async function api<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { 'X-Init-Data': initData, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await res.json().catch(() => null)
  if (!res.ok) throw new ApiError(res.status, data?.error ?? `Request failed (${res.status})`)
  return data as T
}
