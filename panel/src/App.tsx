import { Button, Placeholder, Spinner, Tabbar } from '@telegram-apps/telegram-ui'
import { Archive, Gauge, Globe, ScrollText, Users } from 'lucide-react'
import { useEffect, useState, type ReactElement } from 'react'
import { JobBar } from './components/JobBar'
import { ApiError } from './lib/api'
import { useServerState } from './lib/queries'
import { select } from './lib/telegram'
import { Backups } from './pages/Backups'
import { Logs } from './pages/Logs'
import { Overview } from './pages/Overview'
import { Players } from './pages/Players'
import { Worlds } from './pages/Worlds'

const TABS = [
  { id: 'overview', text: 'Server', icon: Gauge },
  { id: 'players', text: 'Players', icon: Users },
  { id: 'backups', text: 'Backups', icon: Archive },
  { id: 'worlds', text: 'Worlds', icon: Globe },
  { id: 'logs', text: 'Logs', icon: ScrollText },
] as const
type Tab = (typeof TABS)[number]['id']

export function App() {
  const [tab, setTab] = useState<Tab>('overview')
  const { data: state, error, isPending, refetch } = useServerState()
  useEffect(() => { if (state?.name) document.title = state.name }, [state?.name])

  let page: ReactElement
  if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
    return <Placeholder className="full" header="Open this from the bot" description={error.message} />
  } else if (isPending) {
    page = <div className="center full"><Spinner size="l" /></div>
  } else if (!state) {
    page = (
      <Placeholder className="full" header="Can't reach the server"
        description="The bot on the VPS isn't answering. It may be restarting."
        action={<Button size="m" onClick={() => refetch()}>Try again</Button>} />
    )
  } else {
    page = {
      overview: <Overview state={state} />,
      players: <Players state={state} />,
      backups: <Backups busy={state.busy} />,
      worlds: <Worlds busy={state.busy} />,
      logs: <Logs />,
    }[tab]
  }

  return (
    <>
      <main className="page">{page}</main>
      <JobBar />
      <Tabbar className="tabbar">
        {TABS.map(({ id, text, icon: Icon }) => (
          <Tabbar.Item key={id} text={text} selected={tab === id}
            onClick={() => { if (tab !== id) { select(); setTab(id); window.scrollTo(0, 0) } }}>
            <Icon size={26} strokeWidth={1.75} />
          </Tabbar.Item>
        ))}
      </Tabbar>
    </>
  )
}
