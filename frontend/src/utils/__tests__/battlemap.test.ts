import { describe, it, expect } from 'vitest'
import type { BattleMapData, Combatant } from '../../types'
import {
  attackRangeFt,
  computeReachableTiles,
  distanceFeet,
  hasHalfCover,
  resolveBattleMapView,
  tileKey,
} from '../battlemap'

function makeCombatant(overrides: Partial<Combatant> = {}): Combatant {
  return {
    id: 'player',
    name: 'Kaelen',
    side: 'player',
    max_hp: 20,
    current_hp: 20,
    armor_class: 15,
    initiative: 14,
    initiative_bonus: 2,
    speed: 30,
    conditions: [],
    attacks: [],
    x: 0,
    y: 0,
    ...overrides,
  }
}

describe('battlemap utils', () => {
  it('computes 5e Chebyshev distance and attack ranges', () => {
    expect(distanceFeet(0, 0, 0, 0)).toBe(0)
    expect(distanceFeet(1, 1, 2, 2)).toBe(5)
    expect(distanceFeet(0, 0, 4, 2)).toBe(20)

    expect(attackRangeFt({ name: 'Longsword', attack_bonus: 5, damage_dice_count: 1, damage_dice_sides: 8, damage_bonus: 3, damage_type: 'slashing' })).toBe(5)
    expect(attackRangeFt({ name: 'Halberd', attack_bonus: 5, damage_dice_count: 1, damage_dice_sides: 10, damage_bonus: 3, damage_type: 'slashing' })).toBe(10)
    expect(attackRangeFt({ name: 'Longbow', attack_bonus: 5, damage_dice_count: 1, damage_dice_sides: 8, damage_bonus: 3, damage_type: 'piercing', ranged: true })).toBe(60)
  })

  it('detects half cover orthogonally', () => {
    const map: BattleMapData = {
      width: 3,
      height: 3,
      theme: 'dungeon',
      label: 'Room',
      tiles: [
        ['floor', 'cover', 'floor'],
        ['floor', 'floor', 'floor'],
        ['floor', 'floor', 'floor'],
      ],
    }
    expect(hasHalfCover(map, 0, 0)).toBe(true)
    expect(hasHalfCover(map, 1, 1)).toBe(true)
    expect(hasHalfCover(map, 0, 2)).toBe(false)
  })

  it('blocks diagonal corner cutting, enemies, and enforces difficult terrain cost', () => {
    const map: BattleMapData = {
      width: 4,
      height: 3,
      theme: 'dungeon',
      label: 'Hall',
      tiles: [
        ['floor', 'obstacle', 'floor', 'floor'],
        ['obstacle', 'floor', 'difficult', 'floor'],
        ['floor', 'floor', 'floor', 'floor'],
      ],
    }
    const actor = makeCombatant({ x: 0, y: 0, speed: 15 })
    expect(computeReachableTiles(map, actor, [actor]).size).toBe(0) // boxed in diagonally

    const open: BattleMapData = {
      width: 4,
      height: 2,
      theme: 'plains',
      label: 'Field',
      tiles: [
        ['floor', 'difficult', 'floor', 'floor'],
        ['floor', 'floor', 'floor', 'floor'],
      ],
    }
    const hero = makeCombatant({ x: 0, y: 0, speed: 10 })
    const ally = makeCombatant({ id: 'ally', name: 'Lyra', side: 'player', x: 0, y: 1 })
    const foe = makeCombatant({ id: 'enemy_1', name: 'Goblin', side: 'enemy', x: 2, y: 0 })
    const reach = computeReachableTiles(open, hero, [hero, ally, foe])
    expect(reach.has(tileKey(0, 1))).toBe(false) // cannot end on ally
    expect(reach.has(tileKey(2, 0))).toBe(false) // cannot enter enemy
    expect(reach.get(tileKey(1, 0))?.cost).toBe(10) // difficult terrain costs 10 ft
    expect(reach.get(tileKey(1, 1))?.cost).toBe(5)
  })

  it('synthesizes a fallback map for legacy off-grid encounters without mutating input', () => {
    const hero = makeCombatant({ x: null, y: null })
    const goblin = makeCombatant({ id: 'g1', name: 'Goblin', side: 'enemy', x: null, y: null })
    const view = resolveBattleMapView(null, [hero, goblin], 'Legacy')
    expect(view.hasServerPositions).toBe(false)
    expect(view.map.width).toBe(12)
    expect(view.map.height).toBe(8)
    expect(view.tokens[0].x).not.toBeNull()
    expect(view.tokens[1].x).not.toBeNull()
    expect(hero.x).toBeNull()
  })
})
