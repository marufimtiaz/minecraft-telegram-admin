import { Avatar, ButtonCell, Cell, List, Placeholder, Section } from '@telegram-apps/telegram-ui'
import { KeyRound, UserX } from 'lucide-react'
import { useState } from 'react'
import { Sheet } from '../components/Sheet'
import type { ServerState } from '../lib/api'
import { useAction } from '../lib/queries'

export function Players({ state }: { state: ServerState }) {
  const { run } = useAction()
  const [selected, setSelected] = useState<string | null>(null)
  const p = state.status.players
  const close = () => setSelected(null)

  if (state.status.state !== 'running' || !p) {
    return <Placeholder header="Server is offline" description="Players show up here once it's running." />
  }
  return (
    <List>
      {p.names.length === 0 ? (
        <Placeholder header="Nobody's playing" description={state.address ? `Players join at ${state.address}. Up to ${p.max} at once.` : `Up to ${p.max} people can play at once.`} />
      ) : (
        <Section header={`Online now, ${p.online} of ${p.max}`} footer="Tap a player to kick them or reset their password.">
          {p.names.map((name) => (
            <Cell key={name} before={<Avatar size={40} acronym={name[0].toUpperCase()} />}
              onClick={() => setSelected(name)}>
              {name}
            </Cell>
          ))}
        </Section>
      )}
      <Sheet open={selected != null} onClose={close} title={selected}>
        <List>
          <Section footer="Removes their registration. Next time they join, they pick a new password with /register.">
            <ButtonCell before={<KeyRound size={22} />}
              onClick={() => { close(); run(`rp!:${selected}`, `Reset ${selected}'s password?`) }}>
              Reset password
            </ButtonCell>
          </Section>
          <Section>
            <ButtonCell mode="destructive" before={<UserX size={22} />}
              onClick={() => { close(); run(`kick:${selected}`, `Kick ${selected}?`) }}>
              Kick from server
            </ButtonCell>
          </Section>
        </List>
      </Sheet>
    </List>
  )
}
