import { useState } from 'react'
import { PlayersChart } from '../components/PlayersChart'
import type { ServerState } from '../lib/api'
import { checkUpdate, useAction } from '../lib/queries'
import { alert, notify } from '../lib/telegram'
import { uptime } from '../lib/time'
import { Button, Meter, Panel } from '../ui'
import { GameSettings } from './GameSettings'

const STATE_LABEL: Record<string, string> = { running: 'Online', restarting: 'Restarting', exited: 'Offline', stopped: 'Offline' }

export function Overview({ state }: { state: ServerState }) {
  const { run } = useAction()
  const [checking, setChecking] = useState(false)
  const { status, load } = state
  const up = status.state === 'running'
  const players = status.players
  const memPct = load.mem != null && load.mem_limit ? (load.mem / load.mem_limit) * 100 : null
  const cpuPct = load.cpu != null ? Math.min(100, load.cpu / load.cores) : null
  const lamp = up ? 'on' : status.state === 'restarting' ? 'mid' : 'off'

  async function update() {
    setChecking(true)
    try {
      const u = await checkUpdate()
      if (u.error) await alert(`Couldn't check for updates: ${u.error}`)
      else if (!u.target) await alert(`Minecraft ${u.current} is the newest version all your mods support.`)
      else
        await run(`up!:${u.target}`,
          `Update Minecraft ${u.current} to ${u.target}? The world is backed up first, and it rolls back on its own if the server doesn't start.`)
    } finally {
      setChecking(false)
    }
  }

  async function copyAddress() {
    if (!state.address) return
    await navigator.clipboard?.writeText(state.address)
    notify('success')
  }

  return (
    <>
      <header className="hero">
        <h1 className="hero-name">{state.name}</h1>
        <div className="hero-line">
          <span className={`lamp ${lamp}`} aria-hidden />
          <span className="hero-state">{STATE_LABEL[status.state] ?? status.state}</span>
          {state.version && <span>Minecraft {state.version}</span>}
          {up && uptime(status.detail) && <span>{uptime(status.detail)}</span>}
        </div>
        {state.address && (
          <div className="hero-line">
            <button type="button" className="copy" onClick={copyAddress} aria-label={`Copy ${state.address}`}>
              {state.address}
            </button>
          </div>
        )}
      </header>

      {up && players && (
        <Panel title={`${players.online} of ${players.max} playing`}
          note={players.names.length ? players.names.join(', ') : 'Nobody online right now.'}>
          <PlayersChart history={state.history} />
        </Panel>
      )}

      <Panel title="Resources">
        {up && state.tick && (
          <Meter label="Tick time" pct={(state.tick.mspt * state.tick.rate) / 10}
            value={/normally/.test(state.tick.note)
              ? `${state.tick.mspt} of ${1000 / state.tick.rate} ms, ${state.tick.tps} TPS`
              : state.tick.note} />
        )}
        <Meter label="CPU" value={cpuPct == null ? '–' : `${Math.round(cpuPct)}%`} pct={cpuPct} />
        <Meter label="Memory" value={load.mem == null ? '–' : `${load.mem.toFixed(1)} of ${load.mem_limit} GB`} pct={memPct} />
        {load.disk && (
          <Meter label="Disk" value={`${Math.round(load.disk.free_gb)} GB free`}
            pct={(1 - load.disk.free_gb / load.disk.total_gb) * 100} />
        )}
      </Panel>

      <Panel title="Server" note="Restarting disconnects everyone for about a minute.">
        <div className="btn-stack">
          <div className="btn-row">
            <Button disabled={state.busy}
              onClick={() => run('act:restart', 'Restart the server? Players are disconnected for about a minute.')}>
              Restart
            </Button>
            <Button disabled={state.busy} onClick={() => run('/backup')}>Back up</Button>
          </div>
          <Button disabled={state.busy || checking} onClick={update}>
            {checking ? 'Checking…' : 'Check for updates'}
          </Button>
        </div>
      </Panel>

      {up && <GameSettings />}

      <Panel title="New world" note="The current world is archived, not deleted. You can switch back to it under Worlds.">
        <div className="btn-stack">
          <Button danger disabled={state.busy}
            onClick={() => run('rw:ok', 'Start a new world? The current one is archived and players join a freshly generated world.')}>
            Start a new world
          </Button>
        </div>
      </Panel>
    </>
  )
}
