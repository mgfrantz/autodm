import type { Attack, BattleMapData, BattleMapTile, Combatant, SceneEnvironment } from '../types'

export const FEET_PER_SQUARE = 5

const REACH_WEAPON_HINTS = ['glaive', 'halberd', 'lance', 'pike', 'whip']
const SPEED_ZERO_CONDITIONS = new Set([
  'grappled',
  'restrained',
  'paralyzed',
  'petrified',
  'stunned',
  'unconscious',
])
const INCAPACITATING_CONDITIONS = new Set([
  'incapacitated',
  'paralyzed',
  'petrified',
  'stunned',
  'unconscious',
])
const DIFFICULT_TERRAINS = new Set([
  'difficult',
  'heavy_difficult',
  'ice',
  'rubble',
  'undergrowth',
  'water',
  'cliff',
])

const STEPS_8: readonly [number, number][] = [
  [1, 0],
  [-1, 0],
  [0, 1],
  [0, -1],
  [1, 1],
  [1, -1],
  [-1, 1],
  [-1, -1],
]

export function tileKey(x: number, y: number): string {
  return `${x},${y}`
}

/** 5e Chebyshev grid distance in feet. */
export function distanceFeet(ax: number, ay: number, bx: number, by: number): number {
  return Math.max(Math.abs(ax - bx), Math.abs(ay - by)) * FEET_PER_SQUARE
}

export function isPassableTile(tile: BattleMapTile): boolean {
  return tile === 'floor' || tile === 'difficult'
}

export function isGlobalDifficult(env?: SceneEnvironment | null): boolean {
  if (!env?.terrain) return false
  return DIFFICULT_TERRAINS.has(env.terrain.toLowerCase())
}

export function hasHalfCover(map: BattleMapData, x: number, y: number): boolean {
  for (const [dx, dy] of [
    [1, 0],
    [-1, 0],
    [0, 1],
    [0, -1],
  ]) {
    const nx = x + dx
    const ny = y + dy
    if (ny >= 0 && ny < map.height && nx >= 0 && nx < map.width && map.tiles[ny]?.[nx] === 'cover') {
      return true
    }
  }
  return false
}

export function attackRangeFt(attack: Attack): number {
  if (attack.ranged) return 60
  const name = attack.name.toLowerCase()
  if (REACH_WEAPON_HINTS.some((hint) => name.includes(hint))) return 10
  return 5
}

export function getEffectiveSpeed(combatant: Combatant): number {
  const conds = combatant.conditions ?? []
  if (conds.some((c) => SPEED_ZERO_CONDITIONS.has(c.toLowerCase()))) return 0
  return combatant.speed ?? 30
}

export function getAvailableMovement(combatant: Combatant): number {
  const conds = combatant.conditions ?? []
  if (conds.some((c) => INCAPACITATING_CONDITIONS.has(c.toLowerCase()))) return 0
  return Math.max(0, getEffectiveSpeed(combatant) + (combatant.bonus_movement ?? 0) - (combatant.movement_used ?? 0))
}

export interface ReachableEntry {
  x: number
  y: number
  cost: number
  path: [number, number][]
}

/**
 * Mirrors backend `find_reachable_tiles` (8-way Dijkstra, no diagonal
 * corner-cutting, enemies block, allies cost 10 ft to pass and cannot end on).
 */
export function computeReachableTiles(
  map: BattleMapData,
  actor: Combatant,
  combatants: Combatant[],
  globalDifficult = false,
): Map<string, ReachableEntry> {
  const result = new Map<string, ReachableEntry>()
  if (
    actor.x == null ||
    actor.y == null ||
    actor.current_hp <= 0 ||
    actor.x < 0 ||
    actor.x >= map.width ||
    actor.y < 0 ||
    actor.y >= map.height
  ) {
    return result
  }

  const budget = getAvailableMovement(actor)
  if (budget <= 0) return result

  const start: [number, number] = [actor.x, actor.y]
  const startKey = tileKey(actor.x, actor.y)
  const enemies = new Set<string>()
  const allies = new Set<string>()

  for (const c of combatants) {
    if (c.id === actor.id || c.current_hp <= 0 || c.x == null || c.y == null) continue
    const k = tileKey(c.x, c.y)
    if (c.side !== actor.side) enemies.add(k)
    else allies.add(k)
  }

  const canEnter = (x: number, y: number): boolean => {
    if (x < 0 || x >= map.width || y < 0 || y >= map.height) return false
    const tile = map.tiles[y]?.[x]
    if (!tile || !isPassableTile(tile)) return false
    if (enemies.has(tileKey(x, y))) return false
    return true
  }

  const bestCost = new Map<string, number>([[startKey, 0]])
  const bestPath = new Map<string, [number, number][]>([[startKey, [start]]])
  const queue: { x: number; y: number; cost: number }[] = [{ x: start[0], y: start[1], cost: 0 }]

  while (queue.length > 0) {
    queue.sort((a, b) => a.cost - b.cost)
    const cur = queue.shift()!
    const curKey = tileKey(cur.x, cur.y)
    if (cur.cost > (bestCost.get(curKey) ?? budget + 1)) continue

    for (const [dx, dy] of STEPS_8) {
      const nx = cur.x + dx
      const ny = cur.y + dy
      if (!canEnter(nx, ny)) continue
      if (dx !== 0 && dy !== 0 && !(canEnter(cur.x + dx, cur.y) && canEnter(cur.x, cur.y + dy))) {
        continue
      }
      const nextKey = tileKey(nx, ny)
      const tile = map.tiles[ny][nx]
      let stepCost = tile === 'difficult' || globalDifficult ? 10 : 5
      if (allies.has(nextKey)) stepCost = Math.max(stepCost, 10)
      const nextCost = cur.cost + stepCost
      if (nextCost > budget) continue
      if (nextCost < (bestCost.get(nextKey) ?? budget + 1)) {
        bestCost.set(nextKey, nextCost)
        bestPath.set(nextKey, [...(bestPath.get(curKey) ?? [start]), [nx, ny]])
        queue.push({ x: nx, y: ny, cost: nextCost })
      }
    }
  }

  for (const [k, cost] of bestCost.entries()) {
    if (k === startKey || enemies.has(k) || allies.has(k)) continue
    const [sx, sy] = k.split(',').map(Number)
    result.set(k, { x: sx, y: sy, cost, path: bestPath.get(k) ?? [start, [sx, sy]] })
  }
  return result
}

/**
 * Fallback battlemap for legacy saves / fixtures that lack `encounter.battlemap`.
 * Returns a clean 12x8 grid and positioned copies of combatants (does not mutate input).
 */
export function resolveBattleMapView(
  battlemap: BattleMapData | null | undefined,
  combatants: Combatant[],
  fallbackLabel = 'Tactical Arena',
): { map: BattleMapData; tokens: Combatant[]; hasServerPositions: boolean } {
  const hasServerPositions = Boolean(
    battlemap && combatants.every((c) => c.x != null && c.y != null),
  )
  if (battlemap && hasServerPositions) {
    return { map: battlemap, tokens: combatants, hasServerPositions: true }
  }

  const width = battlemap?.width ?? 12
  const height = battlemap?.height ?? 8
  const tiles: BattleMapTile[][] =
    battlemap?.tiles && battlemap.tiles.length === height
      ? battlemap.tiles
      : Array.from({ length: height }, () =>
          Array.from({ length: width }, () => 'floor' as BattleMapTile),
        )

  const used = new Set<string>()
  const midY = Math.floor(height / 2)
  let playerIdx = 0
  let enemyIdx = 0
  const offsets = [0, -1, 1, -2, 2, -3, 3]

  const tokens = combatants.map((c) => {
    if (c.x != null && c.y != null) {
      used.add(tileKey(c.x, c.y))
      return c
    }
    const baseCol = c.side === 'player' ? 2 : Math.max(4, width - 4)
    const idx = c.side === 'player' ? playerIdx++ : enemyIdx++
    const row = Math.max(0, Math.min(height - 1, midY + offsets[idx % offsets.length]))
    let x = baseCol
    const y = row
    while (used.has(tileKey(x, y)) && x < width - 1) x += 1
    used.add(tileKey(x, y))
    return { ...c, x, y }
  })

  return {
    map: {
      width,
      height,
      theme: battlemap?.theme ?? 'dungeon',
      label: battlemap?.label ?? fallbackLabel,
      tiles,
    },
    tokens,
    hasServerPositions: false,
  }
}
