import { Badge, ButtonCell, Cell, List, Section } from '@telegram-apps/telegram-ui'
import { Archive, Download, RotateCw, Sprout } from 'lucide-react'
import { useState } from 'react'
import { PlayersChart } from '../components/PlayersChart'
import type { ServerState } from '../lib/api'
import { checkUpdate, useAction } from '../lib/queries'
import { alert } from '../lib/telegram'
import { uptime } from '../lib/time'

const STATE_LABEL: Record<string, string> = { running: 'Online', restarting: 'Restarting', exited: 'Offline', stopped: 'Offline' }

export function Overview({ state }: { state: ServerState }) {
  const { run } = useAction()
  const [checking, setChecking] = useState(false)
  const { status, load } = state
  const up = status.state === 'running'
  const players = status.players
  const memPct = load.mem != null && load.mem_limit ? (load.mem / load.mem_limit) * 100 : null
  const cpuPct = load.cpu != null ? Math.min(100, load.cpu / load.cores) : null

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

  return (
    <List>
      <Section>
        <Cell
          before={<span className={`status-dot ${up ? 'on' : status.state === 'restarting' ? 'mid' : 'off'}`} />}
          subtitle={[state.version && `Minecraft ${state.version}`, uptime(status.detail)].filter(Boolean).join(', ')}
          after={up && players ? <span className="muted">{players.online} of {players.max}</span> : undefined}
          description={up && players?.names.length ? players.names.join(', ') : undefined}
          multiline
        >
          {STATE_LABEL[status.state] ?? status.state}
        </Cell>
      </Section>

      <Section header="Players, last 24 hours">
        <PlayersChart history={state.history} />
      </Section>

      <Section header="Resources">
        <Meter label="CPU" value={cpuPct == null ? '–' : `${Math.round(cpuPct)}%`} pct={cpuPct} />
        <Meter label="Memory" value={load.mem == null ? '–' : `${load.mem.toFixed(1)} of ${load.mem_limit} GB`} pct={memPct} />
        {load.disk && (
          <Meter label="Disk" value={`${Math.round(load.disk.free_gb)} GB free`}
            pct={(1 - load.disk.free_gb / load.disk.total_gb) * 100} />
        )}
      </Section>

      <Section header="Server" footer="Restarting or switching worlds disconnects everyone for about a minute.">
        <ButtonCell before={<RotateCw size={22} />} disabled={state.busy}
          onClick={() => run('act:restart', 'Restart the server? Players are disconnected for about a minute.')}>
          Restart server
        </ButtonCell>
        <ButtonCell before={<Archive size={22} />} disabled={state.busy} onClick={() => run('/backup')}>
          Back up now
        </ButtonCell>
        <ButtonCell before={<Download size={22} />} disabled={state.busy || checking} onClick={update}
          after={checking ? <Badge type="number" mode="gray">checking</Badge> : undefined}>
          Check for Minecraft update
        </ButtonCell>
      </Section>

      <Section footer="The current world is archived, not deleted. You can switch back to it under Worlds.">
        <ButtonCell mode="destructive" before={<Sprout size={22} />} disabled={state.busy}
          onClick={() => run('rw:ok', 'Start a new world? The current one is archived and players join a freshly generated world.')}>
          Start a new world
        </ButtonCell>
      </Section>
    </List>
  )
}

function Meter({ label, value, pct }: { label: string; value: string; pct: number | null }) {
  const p = Math.max(0, Math.min(100, pct ?? 0))
  return (
    <div className="meter">
      <div className="meter-row"><span className="meter-label">{label}</span><span className="meter-value">{value}</span></div>
      <div className={`meter-bar${p > 85 ? ' high' : ''}`} role="meter" aria-label={label} aria-valuenow={Math.round(p)}
        aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${p}%` }} /></div>
    </div>
  )
}
