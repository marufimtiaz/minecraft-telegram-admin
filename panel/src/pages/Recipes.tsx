import { useMemo, useState } from 'react'
import { Sheet } from '../components/Sheet'
import { BuilderForm } from '../console/Builder'
import { BUILDERS, pretty } from '../console/builders'
import { useCommand, useRecipes, type Recipe, type RecipeBook } from '../lib/queries'
import { alert } from '../lib/telegram'
import { Button, Empty, Loader, Panel, PixelIcon } from '../ui'
import { ICON } from '../icons'
import './Recipes.css'

const STATION: Record<Recipe['how'], string> = {
  craft: 'Crafting table', smelt: 'Furnace', blast: 'Blast furnace', smoke: 'Smoker', campfire: 'Campfire',
  cut: 'Stonecutter', smith: 'Smithing table', brew: 'Brewing stand',
}
const ORDER = Object.keys(STATION)
const POPULAR = ['crafting_table', 'torch', 'chest', 'furnace', 'white_bed', 'iron_pickaxe', 'diamond_sword', 'shield', 'bow',
  'bread', 'bookshelf', 'enchanting_table', 'anvil', 'piston', 'rail', 'glass', 'ladder', 'beacon',
  'potion[potion_contents=healing]', 'potion[potion_contents=night_vision]']
const GIVE = BUILDERS.find((b) => b.short === 'Give items')!

// a tint per material, so a grid reads at a glance without item pictures
const TINTS: [RegExp, string][] = [
  [/potion/, 'potion'], [/redstone/, 'red'], [/diamond|emerald|lapis|quartz|amethyst|prismarine/, 'gem'], [/iron|gold|copper|netherite|chain/, 'metal'],
  [/plank|log|wood|stick|stem|bamboo|hyphae|slab|fence/, 'wood'], [/stone|cobble|deepslate|brick|andesite|diorite|granite|tuff|basalt/, 'stone'],
  [/wool|string|leather|paper|book|carpet/, 'cloth'],
]
const tint = (id: string) => TINTS.find(([re]) => re.test(id))?.[1] ?? ''

/** The items an ingredient stands for: 'stick', '#planks' (a tag) or 'coal|charcoal'. */
function options(ing: string, tags: RecipeBook['tags']) {
  return ing.split('|').flatMap((p) => (p.startsWith('#') ? tags[p.slice(1)] ?? [] : [p]))
}

function label(ing: string, tags: RecipeBook['tags']) {
  const all = options(ing, tags)
  if (all.length === 1) return pretty(all[0])
  if (ing.startsWith('#') && !ing.includes('|')) return `Any ${pretty(ing.slice(1)).toLowerCase()}`
  return all.length === 2 ? `${pretty(all[0])} or ${pretty(all[1]).toLowerCase()}` : `Any of ${all.length}`
}

function Slot({ ing, tags, onPick, n }: { ing: string | null; tags: RecipeBook['tags']; onPick?: (id: string) => void; n?: number }) {
  if (!ing) return <span className="rslot sunken" />
  const first = options(ing, tags)[0] ?? ing
  return (
    <button type="button" className={`rslot sunken ${tint(first)}`} onClick={() => onPick?.(first)}>
      {label(ing, tags)}
      {n != null && n > 1 && <b className="rslot-n">{n}</b>}
    </button>
  )
}

/** One way to make the item: the inputs as the game lays them out, then the result.
 * `any` marks merged cooking recipes, where each input works on its own. */
function RecipeView({ r, tags, onPick, any }: { r: Recipe; tags: RecipeBook['tags']; onPick: (id: string) => void; any?: boolean }) {
  let inputs: (string | null)[] = r.in ?? []
  let cols = r.how === 'brew' ? 1 : Math.min(3, inputs.length)
  if (r.grid) { // pad the shape into the top left of a 3×3 grid, like the crafting table
    const w = r.w ?? 3, h = r.grid.length / w
    inputs = Array.from({ length: 9 }, (_, i) => (i % 3 < w && Math.floor(i / 3) < h ? r.grid![Math.floor(i / 3) * w + (i % 3)] : null))
    cols = 3
  }
  const multi = [...new Set(inputs.filter((i): i is string => !!i && options(i, tags).length > 1))]
  return (
    <div className="recipe">
      <div className="recipe-row">
        <div className="rgrid" style={{ gridTemplateColumns: `repeat(${cols}, var(--rslot))` }}>
          {inputs.map((ing, i) => <Slot key={i} ing={ing} tags={tags} onPick={onPick} />)}
        </div>
        <span className="recipe-arrow" aria-label="makes">→</span>
        <div className="rgrid"><Slot ing={r.out} tags={tags} n={r.n} /></div>
      </div>
      <p className="recipe-note">
        {any && 'Any one of these. '}
        {r.how === 'craft' && !r.grid && inputs.length > 1 && 'Any arrangement. '}
        {r.secs != null && `${r.secs} s${r.xp ? `, ${r.xp} XP` : ''}. `}
        {r.how === 'smith' && 'Template, item, then material. '}
        {r.how === 'brew' && 'Ingredient on top, up to three bottles below. Burns blaze powder. '}
        {multi.map((i) => `${label(i, tags)}: ${options(i, tags).slice(0, 8).map((o) => pretty(o).toLowerCase()).join(', ')}${options(i, tags).length > 8 ? '…' : '.'} `)}
      </p>
    </div>
  )
}

const COOKING: Recipe['how'][] = ['smelt', 'blast', 'smoke', 'campfire']

/** Cooking recipes that differ only in their input become one, listing every input that works. */
function merge(ways: Recipe[]) {
  const out: { r: Recipe; any?: boolean }[] = []
  for (const r of ways) {
    const same = COOKING.includes(r.how) && out.find((o) => o.r.how === r.how && o.r.secs === r.secs && o.r.xp === r.xp && o.r.n === r.n)
    if (same) { same.r = { ...same.r, in: [...same.r.in!, ...r.in!] }; same.any = true }
    else out.push({ r })
  }
  return out
}

export function Recipes({ names }: { names: string[] }) {
  const { data, isPending, error } = useRecipes()
  const command = useCommand()
  const [query, setQuery] = useState('')
  const [stack, setStack] = useState<string[]>([])
  const [giving, setGiving] = useState(false)

  const index = useMemo(() => {
    if (!data) return null
    const byOut = new Map<string, Recipe[]>()
    const usedIn = new Map<string, Set<string>>()
    for (const r of data.recipes) {
      byOut.set(r.out, [...(byOut.get(r.out) ?? []), r])
      for (const ing of [...(r.grid ?? []), ...(r.in ?? [])]) {
        if (ing) for (const o of options(ing, data.tags)) usedIn.set(o, (usedIn.get(o) ?? new Set()).add(r.out))
      }
    }
    return { byOut, usedIn, outs: [...byOut.keys()].sort() }
  }, [data])

  if (isPending) return <div className="center"><Loader label="Loading recipes" /></div>
  if (!data || !index) return <Empty title="Recipes aren't available">{error?.message}</Empty>

  const item = stack.at(-1)
  const open = (id: string) => { setStack((s) => [...s, id]); setQuery(''); document.querySelector('main')?.scrollTo(0, 0) }
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  const found = words.length ? index.outs.filter((o) => words.every((w) => o.includes(w) || pretty(o).toLowerCase().includes(w))) : []
  const ways = item ? [...(index.byOut.get(item) ?? [])].sort((a, b) => ORDER.indexOf(a.how) - ORDER.indexOf(b.how)) : []
  const stations = [...new Set(ways.map((w) => w.how))]
  const uses = item ? [...(index.usedIn.get(item) ?? [])].sort() : []

  async function give(cmds: string[]) {
    setGiving(false)
    const out = (await Promise.all(cmds.map((c) => command(c)))).filter(Boolean).join('\n')
    if (out) await alert(out)
  }

  return (
    <>
      <Panel>
        <input className="field" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
          placeholder={`Search ${index.outs.length} items, e.g. pickaxe`} aria-label="Search recipes" />
        {words.length > 0 && (
          <div className="recipe-chips">
            {found.length === 0 ? <span className="picker-note">Nothing craftable matches.</span>
              : found.slice(0, 60).map((o) => <button key={o} type="button" className="chip" onClick={() => open(o)}>{pretty(o)}</button>)}
          </div>
        )}
        {!words.length && !item && (
          <>
            <p className="panel-note">Popular</p>
            <div className="recipe-chips">
              {POPULAR.filter((o) => index.byOut.has(o)).map((o) => <button key={o} type="button" className="chip" onClick={() => open(o)}>{pretty(o)}</button>)}
            </div>
          </>
        )}
      </Panel>

      {item && !words.length && (
        <>
          <div className="recipe-head">
            {stack.length > 1 && <button type="button" className="chip" onClick={() => setStack((s) => s.slice(0, -1))}>‹ {pretty(stack.at(-2)!)}</button>}
            <h1>{pretty(item)}</h1>
            <Button className="recipe-give" onClick={() => setGiving(true)}><PixelIcon art={ICON.chest} size={20} />Give</Button>
          </div>
          {ways.length === 0 && (item === 'potion[potion_contents=water]'
            ? <Empty title="Fill a glass bottle">Use an empty glass bottle on water or a filled cauldron.</Empty>
            : <Empty title="Can't be crafted">It's found in the world, dropped by mobs or traded for.</Empty>)}
          {stations.map((how) => (
            <Panel key={how} title={STATION[how]}>
              {merge(ways.filter((w) => w.how === how)).map(({ r, any }, i) => <RecipeView key={i} r={r} any={any} tags={data.tags} onPick={open} />)}
            </Panel>
          ))}
          {uses.length > 0 && (
            <Panel title={`Used to make ${uses.length} thing${uses.length === 1 ? '' : 's'}`}>
              <div className="recipe-chips">
                {uses.slice(0, 80).map((o) => <button key={o} type="button" className="chip" onClick={() => open(o)}>{pretty(o)}</button>)}
              </div>
            </Panel>
          )}
        </>
      )}

      <Sheet open={giving} onClose={() => setGiving(false)}
        title={<span className="sheet-head"><PixelIcon art={GIVE.icon} size={30} />Give {item && pretty(item).toLowerCase()}</span>}>
        {giving && item && <BuilderForm key={item} b={GIVE} online={names} initial={{ item }} onRun={give} />}
      </Sheet>
    </>
  )
}
