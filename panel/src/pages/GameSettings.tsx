import { useCommand, useGame } from '../lib/queries'
import { Button, Loader, Panel, SlotRow } from '../ui'

const DIFFICULTIES = ['peaceful', 'easy', 'normal', 'hard']
const RULES: Record<string, string> = {
  keep_inventory: 'Keep items on death',
  advance_time: 'Day and night cycle',
  advance_weather: 'Weather changes',
  spawn_mobs: 'Mobs spawn',
  mob_griefing: 'Mobs break blocks',
  pvp: 'Players can hurt each other',
  fall_damage: 'Fall damage',
  spawn_phantoms: 'Phantoms at night',
  immediate_respawn: 'Skip the death screen',
}

/** Difficulty and common game rules, applied instantly over the console. */
export function GameSettings() {
  const { data, isPending, error } = useGame()
  const command = useCommand()

  return (
    <Panel title="Game rules" note={error ? error.message : 'Changes apply right away, no restart needed.'}>
      {isPending ? <Loader /> : data && (
        <div className="slots">
          <div className="btn-row" role="group" aria-label="Difficulty">
            {DIFFICULTIES.map((d) => (
              <Button key={d} on={data.difficulty === d} aria-pressed={data.difficulty === d}
                onClick={() => command(`difficulty ${d}`)}>
                {d[0].toUpperCase() + d.slice(1)}
              </Button>
            ))}
          </div>
          {Object.entries(RULES).map(([rule, label]) => {
            const on = data.rules[rule] === 'true'
            return (
              <SlotRow key={rule} title={label} onClick={() => command(`gamerule ${rule} ${!on}`)}
                side={<span className={`toggle ${on ? 'on' : ''}`}>{on ? 'On' : 'Off'}</span>} />
            )
          })}
        </div>
      )}
    </Panel>
  )
}
