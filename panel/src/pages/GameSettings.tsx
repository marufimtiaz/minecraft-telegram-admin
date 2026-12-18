import { ICON } from '../icons'
import { useCommand, useGame } from '../lib/queries'
import { Loader, Panel, Tile } from '../ui'

const DIFFICULTIES = [
  ['peaceful', 'Peaceful', ICON.heart], ['easy', 'Easy', ICON.mob], ['normal', 'Normal', ICON.sword], ['hard', 'Hard', ICON.skull],
] as const
const RULES = [
  ['keep_inventory', 'Keep items on death', ICON.chest],
  ['advance_time', 'Day and night', ICON.sun],
  ['advance_weather', 'Weather changes', ICON.rain],
  ['spawn_mobs', 'Mobs spawn', ICON.mob],
  ['mob_griefing', 'Mobs break blocks', ICON.tnt],
  ['pvp', 'Players hurt players', ICON.sword],
  ['fall_damage', 'Fall damage', ICON.feather],
  ['spawn_phantoms', 'Phantoms', ICON.moon],
  ['immediate_respawn', 'Skip death screen', ICON.bed],
] as const

/** Difficulty and common game rules, applied instantly over the console. */
export function GameSettings() {
  const { data, isPending, error } = useGame()
  const command = useCommand()

  return (
    <Panel title="Game rules" note={error ? error.message : 'Tap to switch. Changes apply right away, no restart needed.'}>
      {isPending ? <Loader /> : data && (
        <div className="slots">
          <div className="tiles four" role="radiogroup" aria-label="Difficulty">
            {DIFFICULTIES.map(([d, label, icon]) => (
              <Tile key={d} icon={icon} label={label} on={data.difficulty === d} role="radio" aria-checked={data.difficulty === d}
                onClick={() => command(`difficulty ${d}`)} />
            ))}
          </div>
          <div className="tiles">
            {RULES.map(([rule, label, icon]) => {
              const on = data.rules[rule] === 'true'
              return (
                <Tile key={rule} icon={icon} label={label} sub={on ? 'On' : 'Off'} on={on} role="switch" aria-checked={on}
                  onClick={() => command(`gamerule ${rule} ${!on}`)} />
              )
            })}
          </div>
        </div>
      )}
    </Panel>
  )
}
