// Guided commands: a small form per task, turned into the exact command it runs.
// Syntax checked against Minecraft 26.4.
import { ICON } from '../icons'

export type ListName = 'items' | 'blocks' | 'mobs' | 'effects' | 'enchantments' | 'structures' | 'biomes'
export type Field = { key: string; label: string; def?: string; optional?: boolean; showIf?: (v: Values) => boolean } & (
  | { kind: 'player'; all?: boolean }
  | { kind: 'pick'; list: ListName }
  | { kind: 'number'; min: number; max: number; presets?: number[] }
  | { kind: 'choice'; options: [string, string][] }
  | { kind: 'text'; placeholder?: string }
  | { kind: 'toggle' }
)
export type Values = Record<string, string>
export type Builder = {
  group: string
  title: string
  short: string
  icon: string
  about: string
  fields: Field[]
  build: (v: Values) => string[]
  risky?: boolean
}

const q = (text: string) => JSON.stringify(text) // a quoted string, valid in commands and SNBT
const on = (v: string) => v === 'true'
const player = (all = false, label = 'Player'): Field => ({ key: 'p', label, kind: 'player', all })
const at = (v: Values, cmd: string) => `execute at ${v.p} run ${cmd}`

export const BUILDERS: Builder[] = [
  // ---- spawning
  {
    group: 'Spawn', title: 'Spawn a mob', short: 'Spawn mob', icon: ICON.mob, about: 'Spawns mobs right where a player is standing.',
    fields: [
      { key: 'mob', label: 'Mob', kind: 'pick', list: 'mobs', def: 'zombie' },
      player(false, 'Next to'),
      { key: 'n', label: 'How many', kind: 'number', min: 1, max: 20, def: '1', presets: [1, 5, 10] },
      { key: 'name', label: 'Name tag', kind: 'text', optional: true, placeholder: 'Bob' },
      { key: 'baby', label: 'Baby', kind: 'toggle', def: 'false' },
      { key: 'still', label: 'Frozen in place (no AI)', kind: 'toggle', def: 'false' },
    ],
    build: (v) => {
      const nbt = [v.name && `CustomName:${q(v.name)},PersistenceRequired:1b`, on(v.baby) && 'IsBaby:1b', on(v.still) && 'NoAI:1b']
        .filter(Boolean).join(',')
      return Array(Number(v.n)).fill(at(v, `summon ${v.mob} ~ ~ ~${nbt ? ` {${nbt}}` : ''}`))
    },
  },
  {
    group: 'Spawn', title: 'Strike lightning', short: 'Lightning', icon: ICON.lightning, about: 'A lightning bolt hits the player. It hurts.',
    fields: [player()], build: (v) => [at(v, 'summon lightning_bolt ~ ~ ~')], risky: true,
  },
  {
    group: 'Spawn', title: 'Place a block', short: 'Place block', icon: ICON.block, about: 'Puts a block where a player stands or just below their feet.',
    fields: [
      player(), { key: 'block', label: 'Block', kind: 'pick', list: 'blocks', def: 'diamond_block' },
      { key: 'where', label: 'Where', kind: 'choice', def: '~ ~-1 ~', options: [['~ ~-1 ~', 'Under their feet'], ['~ ~ ~', 'Where they stand']] },
    ],
    build: (v) => [at(v, `setblock ${v.where} ${v.block}`)],
  },

  // ---- items
  {
    group: 'Items', title: 'Give items', short: 'Give items', icon: ICON.chest, about: 'Puts items straight into the inventory.',
    fields: [player(true), { key: 'item', label: 'Item', kind: 'pick', list: 'items', def: 'diamond' },
      { key: 'n', label: 'How many', kind: 'number', min: 1, max: 999, def: '1', presets: [1, 16, 64] }],
    build: (v) => [`give ${v.p} ${v.item} ${v.n}`],
  },
  {
    group: 'Items', title: 'Give an enchanted item', short: 'Enchanted item', icon: ICON.sword, about: 'Any enchantment at any level, even ones the game would not allow.',
    fields: [
      player(true), { key: 'item', label: 'Item', kind: 'pick', list: 'items', def: 'diamond_sword' },
      { key: 'ench', label: 'Enchantment', kind: 'pick', list: 'enchantments', def: 'sharpness' },
      { key: 'lvl', label: 'Level', kind: 'number', min: 1, max: 255, def: '5', presets: [5, 10, 100] },
      { key: 'name', label: 'Custom name', kind: 'text', optional: true, placeholder: 'Excalibur' },
    ],
    build: (v) => [`give ${v.p} ${v.item}[enchantments={${v.ench}:${v.lvl}}${v.name ? `,custom_name=${q(v.name)}` : ''}] 1`],
  },
  {
    group: 'Items', title: 'Enchant what they are holding', short: 'Enchant held', icon: ICON.book, about: 'Uses normal rules: the enchantment has to fit the item.',
    fields: [player(), { key: 'ench', label: 'Enchantment', kind: 'pick', list: 'enchantments', def: 'unbreaking' },
      { key: 'lvl', label: 'Level', kind: 'number', min: 1, max: 5, def: '3' }],
    build: (v) => [`enchant ${v.p} ${v.ench} ${v.lvl}`],
  },
  {
    group: 'Items', title: 'Rename what they are holding', short: 'Rename held', icon: ICON.tag,
    about: 'Gives the item in their main hand a new name.',
    fields: [player(), { key: 'name', label: 'New name', kind: 'text', placeholder: 'Lucky pickaxe' }],
    build: (v) => [`item modify entity ${v.p} weapon.mainhand {type:"minecraft:set_name",name:${q(v.name)},target:"custom_name"}`],
  },
  {
    group: 'Items', title: 'Repair what they are holding', short: 'Repair held', icon: ICON.anvil, about: 'Fully restores the durability of the item in their main hand.',
    fields: [player()], build: (v) => [`item modify entity ${v.p} weapon.mainhand {type:"minecraft:set_damage",damage:1.0}`],
  },
  {
    group: 'Items', title: 'Take items away', short: 'Take items', icon: ICON.barrier, about: 'Removes one kind of item, or empties the whole inventory if you leave the item blank.',
    fields: [player(true), { key: 'item', label: 'Item (blank = everything)', kind: 'pick', list: 'items', optional: true }],
    build: (v) => [`clear ${v.p}${v.item ? ` ${v.item}` : ''}`], risky: true,
  },

  // ---- effects
  {
    group: 'Effects', title: 'Give an effect', short: 'Give effect', icon: ICON.potion, about: 'Speed, night vision, strength, invisibility and the rest.',
    fields: [
      player(true), { key: 'fx', label: 'Effect', kind: 'pick', list: 'effects', def: 'night_vision' },
      { key: 'forever', label: 'Until cleared', kind: 'toggle', def: 'false' },
      { key: 's', label: 'Seconds', kind: 'number', min: 1, max: 3600, def: '300', presets: [60, 300, 1800], showIf: (v) => v.forever !== 'true' },
      { key: 'lvl', label: 'Level', kind: 'number', min: 1, max: 10, def: '1' },
      { key: 'hide', label: 'Hide the particles', kind: 'toggle', def: 'true' },
    ],
    build: (v) => [`effect give ${v.p} ${v.fx} ${on(v.forever) ? 'infinite' : v.s} ${Number(v.lvl) - 1} ${v.hide}`],
  },
  {
    group: 'Effects', title: 'Heal and feed', short: 'Heal and feed', icon: ICON.heart, about: 'Full health and a full hunger bar.',
    fields: [player(true)],
    build: (v) => [`effect give ${v.p} instant_health 1 4 true`, `effect give ${v.p} saturation 1 20 true`],
  },
  {
    group: 'Effects', title: 'Remove all effects', short: 'Clear effects', icon: ICON.milk, about: 'Clears every effect, good and bad.',
    fields: [player(true)], build: (v) => [`effect clear ${v.p}`],
  },

  // ---- players
  {
    group: 'Players', title: 'Change game mode', short: 'Game mode', icon: ICON.pickaxe, about: 'Survival, creative, adventure or spectator.',
    fields: [player(true), { key: 'mode', label: 'Mode', kind: 'choice', def: 'creative',
      options: [['survival', 'Survival'], ['creative', 'Creative'], ['adventure', 'Adventure'], ['spectator', 'Spectator']] }],
    build: (v) => [`gamemode ${v.mode} ${v.p}`],
  },
  {
    group: 'Players', title: 'Teleport to a player', short: 'Go to player', icon: ICON.pearl, about: 'Moves one player (or everyone) to another player.',
    fields: [player(true, 'Who'), { key: 'to', label: 'To', kind: 'player' }],
    build: (v) => [`tp ${v.p} ${v.to}`],
  },
  {
    group: 'Players', title: 'Teleport to coordinates', short: 'Go to coords', icon: ICON.portal, about: 'Press F3 in the game to see coordinates. The first world is the overworld.',
    fields: [player(true, 'Who'),
      { key: 'x', label: 'X', kind: 'number', min: -30000000, max: 30000000, def: '0' },
      { key: 'y', label: 'Y (height)', kind: 'number', min: -64, max: 320, def: '100' },
      { key: 'z', label: 'Z', kind: 'number', min: -30000000, max: 30000000, def: '0' }],
    build: (v) => [`tp ${v.p} ${v.x} ${v.y} ${v.z}`],
  },
  {
    group: 'Players', title: 'Give or set experience', short: 'Experience', icon: ICON.xp, about: 'Levels are what the green number shows.',
    fields: [player(true), { key: 'how', label: 'Do', kind: 'choice', def: 'add', options: [['add', 'Add'], ['set', 'Set to']] },
      { key: 'n', label: 'Amount', kind: 'number', min: 0, max: 10000, def: '10', presets: [5, 10, 30] },
      { key: 'unit', label: 'Of', kind: 'choice', def: 'levels', options: [['levels', 'Levels'], ['points', 'Points']] }],
    build: (v) => [`xp ${v.how} ${v.p} ${v.n} ${v.unit}`],
  },
  {
    group: 'Players', title: 'Set their respawn point', short: 'Respawn point', icon: ICON.bed, about: 'They respawn where they are standing now.',
    fields: [player()], build: (v) => [`spawnpoint ${v.p}`],
  },
  {
    group: 'Players', title: 'Kill a player', short: 'Kill', icon: ICON.skull, about: 'They drop their items unless "Keep items on death" is on.',
    fields: [player()], build: (v) => [`kill ${v.p}`], risky: true,
  },

  // ---- world
  {
    group: 'World', title: 'Set the time', short: 'Time', icon: ICON.sun, about: 'Changes the time of day for everyone.',
    fields: [{ key: 't', label: 'Time', kind: 'choice', def: 'day',
      options: [['day', 'Morning'], ['noon', 'Noon'], ['night', 'Night'], ['midnight', 'Midnight']] }],
    build: (v) => [`time set ${v.t}`],
  },
  {
    group: 'World', title: 'Change the weather', short: 'Weather', icon: ICON.rain, about: 'Weather goes back to normal after the time is up.',
    fields: [{ key: 'w', label: 'Weather', kind: 'choice', def: 'clear', options: [['clear', 'Clear'], ['rain', 'Rain'], ['thunder', 'Thunderstorm']] },
      { key: 'm', label: 'Minutes', kind: 'number', min: 1, max: 1440, def: '20', presets: [10, 60, 1440] }],
    build: (v) => [`weather ${v.w} ${Number(v.m) * 60}s`],
  },
  {
    group: 'World', title: 'Move the world spawn', short: 'World spawn', icon: ICON.compass, about: 'New players and players without a bed start where this player stands.',
    fields: [player()], build: (v) => [at(v, 'setworldspawn ~ ~ ~')], risky: true,
  },
  {
    group: 'World', title: 'Find a structure', short: 'Find structure', icon: ICON.map, about: 'Finds the nearest village, temple, stronghold and so on near a player.',
    fields: [player(false, 'Near'), { key: 's', label: 'Structure', kind: 'pick', list: 'structures', def: '#village' }],
    build: (v) => [at(v, `locate structure ${v.s}`)],
  },
  {
    group: 'World', title: 'Find a biome', short: 'Find biome', icon: ICON.tree, about: 'Finds the nearest biome of a kind near a player.',
    fields: [player(false, 'Near'), { key: 'b', label: 'Biome', kind: 'pick', list: 'biomes', def: 'cherry_grove' }],
    build: (v) => [at(v, `locate biome ${v.b}`)],
  },
  {
    group: 'World', title: 'Resize the world border', short: 'World border', icon: ICON.border, about: 'How wide the playable world is, in blocks, centred on the border centre.',
    fields: [{ key: 'n', label: 'Width in blocks', kind: 'number', min: 16, max: 59999968, def: '10000', presets: [1000, 5000, 20000] }],
    build: (v) => [`worldborder set ${v.n}`], risky: true,
  },

  // ---- messages
  {
    group: 'Messages', title: 'Show a big title', short: 'Big title', icon: ICON.title, about: 'Large text across the middle of the screen for a few seconds.',
    fields: [player(true, 'For'), { key: 'text', label: 'Title', kind: 'text', placeholder: 'Welcome!' },
      { key: 'sub', label: 'Smaller line below', kind: 'text', optional: true, placeholder: 'Have fun' }],
    build: (v) => [...(v.sub ? [`title ${v.p} subtitle ${q(v.sub)}`] : []), `title ${v.p} title ${q(v.text)}`],
  },
  {
    group: 'Messages', title: 'Message above the hotbar', short: 'Hotbar text', icon: ICON.bubble, about: 'A short line just above the hotbar.',
    fields: [player(true, 'For'), { key: 'text', label: 'Message', kind: 'text', placeholder: 'Dinner in 10 minutes' }],
    build: (v) => [`title ${v.p} actionbar ${q(v.text)}`],
  },
  {
    group: 'Messages', title: 'Private message', short: 'Private message', icon: ICON.letter, about: 'Only this player sees it.',
    fields: [player(), { key: 'text', label: 'Message', kind: 'text', placeholder: 'Hi!' }],
    build: (v) => [`msg ${v.p} ${v.text}`],
  },
]

/** One-tap choices shown above the search, per list. */
export const COMMON: Record<ListName, string[]> = {
  mobs: ['zombie', 'skeleton', 'creeper', 'spider', 'cow', 'sheep', 'pig', 'chicken', 'wolf', 'cat', 'horse', 'villager'],
  items: ['diamond', 'iron_ingot', 'golden_apple', 'cooked_beef', 'torch', 'oak_log', 'ender_pearl', 'elytra',
    'totem_of_undying', 'diamond_pickaxe', 'netherite_sword', 'experience_bottle'],
  blocks: ['diamond_block', 'gold_block', 'glass', 'oak_planks', 'stone', 'torch', 'chest', 'crafting_table'],
  effects: ['night_vision', 'speed', 'haste', 'regeneration', 'strength', 'jump_boost', 'invisibility', 'fire_resistance',
    'water_breathing', 'slow_falling'],
  enchantments: ['sharpness', 'efficiency', 'unbreaking', 'mending', 'fortune', 'protection', 'looting', 'silk_touch',
    'feather_falling', 'power'],
  structures: ['#village', 'stronghold', 'ancient_city', 'mansion', 'trial_chambers', 'monument', 'desert_pyramid', '#shipwreck'],
  biomes: ['cherry_grove', 'mushroom_fields', 'jungle', 'desert', 'snowy_plains', 'badlands', 'dark_forest', 'pale_garden'],
}

/** diamond_sword -> Diamond sword, #village -> Any village */
const BASE_POTIONS = ['awkward', 'mundane', 'thick']

/** 'potion[potion_contents=long_swiftness]' → 'Potion of swiftness (long)', as /give spells a potion. */
function prettyPotion(kind: string, p: string): string {
  const name = kind === 'potion' ? 'Potion' : pretty(kind)
  if (p === 'water') return kind === 'potion' ? 'Water bottle' : `${name.replace(/ potion$/, '')} water bottle`
  // the game's own names: 'Awkward splash potion', 'Splash potion of swiftness'
  if (BASE_POTIONS.includes(p)) return `${pretty(p)} ${name.toLowerCase()}`
  const effect = p.replace(/^(long|strong)_/, '').replace(/_/g, ' ')
  return `${name} of ${effect}${p.startsWith('strong_') ? ' II' : p.startsWith('long_') ? ' (long)' : ''}`
}

export function pretty(id: string): string {
  const potion = /^(\w+)\[potion_contents=(\w+)\]$/.exec(id)
  if (potion) return prettyPotion(potion[1], potion[2])
  const words = id.replace(/^#/, '').replace(/_/g, ' ')
  return (id.startsWith('#') ? `Any ${words}` : words[0].toUpperCase() + words.slice(1))
}
