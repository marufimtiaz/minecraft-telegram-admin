import { useQuery } from '@tanstack/react-query'
import type { ServerState } from '../lib/api'
import { Empty, Loader, Switch } from '../ui'
import { Backups } from './Backups'
import { GameSettings } from './GameSettings'
import { Worlds } from './Worlds'

const VIEWS = [['map', 'Map'], ['rules', 'Rules'], ['backups', 'Backups'], ['saved', 'Saved worlds']] as const
export type WorldView = (typeof VIEWS)[number][0]

/** The live BlueMap of the world, served by the server itself under /map/. */
function WorldMap({ running }: { running: boolean }) {
  const { isPending, isError } = useQuery({
    queryKey: ['map', running],
    // BlueMap's own settings; without the mod this path falls through to the panel's HTML, which isn't JSON
    queryFn: async () => { await (await fetch('/map/settings.json')).json(); return true },
    enabled: running, retry: false, staleTime: 60_000,
  })
  if (!running) return <Empty title="Server is offline">The map comes back once it's running.</Empty>
  if (isPending) return <div className="center"><Loader label="Loading the map" /></div>
  if (isError) return <Empty title="The map isn't running">It needs the BlueMap mod on the server.</Empty>
  return <iframe className="map-frame" src="/map/" title="World map" />
}

/** Everything about the world: its map, its rules, backups and archived worlds. */
export function World({ state, view, onView }: { state: ServerState; view: WorldView; onView: (v: WorldView) => void }) {
  const running = state.status.state === 'running'
  return (
    <>
      <Switch options={VIEWS} value={view} onChange={onView} label="World" />
      {view === 'map' && <WorldMap running={running} />}
      {view === 'rules' && (running
        ? <GameSettings />
        : <Empty title="Server is offline">Rules can be changed once it's running.</Empty>)}
      {view === 'backups' && <Backups busy={state.busy} />}
      {view === 'saved' && <Worlds busy={state.busy} />}
    </>
  )
}
