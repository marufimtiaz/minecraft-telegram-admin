import { useEffect, useRef, useState, type ReactElement } from 'react'
import { Hotbar } from './components/Hotbar'
import { JobBar } from './components/JobBar'
import { ApiError } from './lib/api'
import { useServerState } from './lib/queries'
import { select } from './lib/telegram'
import { Backups } from './pages/Backups'
import { Console } from './pages/Console'
import { Logs } from './pages/Logs'
import { Overview } from './pages/Overview'
import { Players } from './pages/Players'
import { Recipes } from './pages/Recipes'
import { Worlds } from './pages/Worlds'
import { Button, Empty, ICONS, Loader } from './ui'

const TABS = [
  { id: 'overview', text: 'Server', icon: ICONS.server },
  { id: 'players', text: 'Players', icon: ICONS.players },
  { id: 'backups', text: 'Backups', icon: ICONS.backups },
  { id: 'worlds', text: 'Worlds', icon: ICONS.worlds },
  { id: 'logs', text: 'Logs', icon: ICONS.logs },
  { id: 'recipes', text: 'Recipes', icon: ICONS.recipes },
  { id: 'console', text: 'Console', icon: ICONS.console },
] as const
type Tab = (typeof TABS)[number]['id']

export function App() {
  const [tab, setTab] = useState<Tab>('overview')
  const main = useRef<HTMLElement>(null)
  const { data: state, error, isPending, refetch } = useServerState()
  useEffect(() => { if (state?.name) document.title = state.name }, [state?.name])

  if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
    return <div className="app"><div className="full"><Empty title="Open this from the bot">{error.message}</Empty></div></div>
  }

  let page: ReactElement
  if (isPending) {
    page = <div className="center"><Loader /></div>
  } else if (!state) {
    page = (
      <div className="full">
        <Empty title="Can't reach the server" action={<Button onClick={() => refetch()}>Try again</Button>}>
          The bot isn't answering. It may be restarting.
        </Empty>
      </div>
    )
  } else {
    page = {
      overview: <Overview state={state} />,
      players: <Players state={state} />,
      backups: <Backups busy={state.busy} />,
      worlds: <Worlds busy={state.busy} />,
      logs: <Logs />,
      recipes: <Recipes names={state.status.players?.names ?? []} />,
      console: <Console names={state.status.players?.names ?? []} />,
    }[tab]
  }

  return (
    <div className="app">
      <main ref={main} className={tab === 'logs' ? 'page fill' : 'page'}>{page}</main>
      <JobBar />
      <Hotbar tabs={TABS} value={tab}
        onChange={(id) => { select(); setTab(id); main.current?.scrollTo(0, 0) }} />
    </div>
  )
}
