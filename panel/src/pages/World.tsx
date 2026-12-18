import { useState } from 'react'
import type { ServerState } from '../lib/api'
import { Empty, Switch } from '../ui'
import { Backups } from './Backups'
import { GameSettings } from './GameSettings'
import { Worlds } from './Worlds'

const VIEWS = [['rules', 'Rules'], ['backups', 'Backups'], ['saved', 'Saved worlds']] as const

/** Everything that changes or saves the world: its rules, backups and archived worlds. */
export function World({ state }: { state: ServerState }) {
  const [view, setView] = useState<(typeof VIEWS)[number][0]>('rules')
  return (
    <>
      <Switch options={VIEWS} value={view} onChange={setView} label="World" />
      {view === 'rules' && (state.status.state === 'running'
        ? <GameSettings />
        : <Empty title="Server is offline">Rules can be changed once it's running.</Empty>)}
      {view === 'backups' && <Backups busy={state.busy} />}
      {view === 'saved' && <Worlds busy={state.busy} />}
    </>
  )
}
