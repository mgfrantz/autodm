import type { Attack } from '../types'

/**
 * Hide the zero-die fallback Unarmed Strike when the character has a real weapon
 * equipped, while preserving Monk martial-arts Unarmed Strike and bare-handed play.
 */
export function visibleAttacks(attacks: Attack[]): Attack[] {
  const hasWeapon = attacks.some((atk) => atk.name !== 'Unarmed Strike')
  if (!hasWeapon) return attacks
  return attacks.filter(
    (atk) => !(atk.name === 'Unarmed Strike' && atk.damage_dice_count === 0),
  )
}

/** Format an attack's damage expression without showing misleading "0" damage. */
export function formatAttackDamage(atk: Attack): string {
  if (atk.damage_dice_count > 0) {
    const bonus = atk.damage_bonus !== 0
      ? `${atk.damage_bonus > 0 ? '+' : ''}${atk.damage_bonus}`
      : ''
    return `${atk.damage_dice_count}d${atk.damage_dice_sides}${bonus}`
  }
  return String(Math.max(1, atk.damage_bonus))
}

/** Mirror the backend's 5e Extra Attack allowance per Attack action. */
export function attacksPerAction(charClass: string | undefined, level = 1): number {
  const cls = (charClass ?? '').toLowerCase()
  const lvl = level || 1
  if (cls === 'fighter') {
    if (lvl >= 20) return 4
    if (lvl >= 11) return 3
    if (lvl >= 5) return 2
    return 1
  }
  if ((cls === 'paladin' || cls === 'ranger' || cls === 'barbarian' || cls === 'monk') && lvl >= 5) {
    return 2
  }
  return 1
}
