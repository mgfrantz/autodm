/**
 * Static reference data + form types for the character-creation wizard.
 *
 * Everything here is frontend-only content (no backend dependency): the
 * race/class pick lists, the class "calling" descriptions, skill-name
 * labels for the background preview, and the typed shape of the wizard
 * form shared by every step component.
 */

import type { AbilityKey } from '../../utils/statRecommend'

// --- Wizard form ----------------------------------------------------------

/** The full wizard form — one object, preserved across all steps. */
export interface CharacterForm {
  name: string
  race: string
  char_class: string
  background: string
  alignment: string
  strength: number
  dexterity: number
  constitution: number
  intelligence: number
  wisdom: number
  charisma: number
  backstory: string
  /** Seeded with one empty row so traits are editable from the start. */
  personality_traits: string[]
  ideal: string
  bond: string
  flaw: string
}

/** Generic single-field updater, shared by all step components. */
export type FormUpdate = <K extends keyof CharacterForm>(
  key: K,
  value: CharacterForm[K],
) => void

/** Inline validation messages, keyed by the step field they belong to. */
export type WizardErrors = Partial<Record<'name' | 'abilities', string>>

// --- Races & classes ------------------------------------------------------

export const RACES = [
  'Human', 'Elf', 'Dwarf', 'Halfling', 'Gnome',
  'Half-Elf', 'Half-Orc', 'Tiefling', 'Dragonborn',
] as const

export const CLASSES = [
  'Barbarian', 'Bard', 'Cleric', 'Druid', 'Fighter', 'Monk',
  'Paladin', 'Ranger', 'Rogue', 'Sorcerer', 'Warlock', 'Wizard',
] as const

/** Short class identity blurbs shown on the Calling step cards. */
export interface ClassProfile {
  blurb: string
  /** The ability the class relies on most — shown as a gold badge. */
  primary: string
}

export const CLASS_PROFILES: Record<string, ClassProfile> = {
  Barbarian: { blurb: 'A fierce warrior of primal rage who shrugs off wounds and hits harder the longer a fight lasts.', primary: 'Strength' },
  Bard: { blurb: 'An inspiring spellcaster who weaves magic through music, wit, and silver-tongued charm.', primary: 'Charisma' },
  Cleric: { blurb: 'A divine champion bound to a deity, healing allies and smiting foes with holy power.', primary: 'Wisdom' },
  Druid: { blurb: 'A priest of the old green magic, calling storms, beasts, and wearing their shapes.', primary: 'Wisdom' },
  Fighter: { blurb: 'A master of weapons and armor with more training, styles, and versatility than any other warrior.', primary: 'Strength' },
  Monk: { blurb: 'A disciplined martial artist who channels ki through fists, reflexes, and stillness.', primary: 'Dexterity' },
  Paladin: { blurb: 'A holy knight bound by an oath, trading blows with divine smites and unbreakable conviction.', primary: 'Strength' },
  Ranger: { blurb: 'A wilderness hunter who tracks favored enemies and rains arrows from the tree line.', primary: 'Dexterity' },
  Rogue: { blurb: 'A cunning opportunist — sneak attacks, deft fingers, and first strike from the shadows.', primary: 'Dexterity' },
  Sorcerer: { blurb: 'A spellcaster born with wild magic in the blood, shaped by sheer force of will.', primary: 'Charisma' },
  Warlock: { blurb: 'A seeker sworn to a mysterious patron, trading service for eldritch power.', primary: 'Charisma' },
  Wizard: { blurb: 'A scholar of the arcane who bends reality through years of study and a grimoire of spells.', primary: 'Intelligence' },
}

// --- Abilities ------------------------------------------------------------

export const ABILITIES: ReadonlyArray<{ key: AbilityKey; label: string }> = [
  { key: 'strength', label: 'Strength' },
  { key: 'dexterity', label: 'Dexterity' },
  { key: 'constitution', label: 'Constitution' },
  { key: 'intelligence', label: 'Intelligence' },
  { key: 'wisdom', label: 'Wisdom' },
  { key: 'charisma', label: 'Charisma' },
]

/** 5e ability modifier (floor((score − 10) / 2)). */
export const abilityModifier = (score: number): number =>
  Math.floor((score - 10) / 2)

/** Signed display form, e.g. "+3" / "−1". */
export const formatModifier = (mod: number): string =>
  mod >= 0 ? `+${mod}` : `${mod}`

// --- Skill labels (background preview) -------------------------------------

export const SKILL_LABELS: Record<string, string> = {
  athletics: 'Athletics', acrobatics: 'Acrobatics', sleight_of_hand: 'Sleight of Hand', stealth: 'Stealth',
  arcana: 'Arcana', history: 'History', investigation: 'Investigation', nature: 'Nature', religion: 'Religion',
  animal_handling: 'Animal Handling', insight: 'Insight', medicine: 'Medicine', perception: 'Perception', survival: 'Survival',
  deception: 'Deception', intimidation: 'Intimidation', performance: 'Performance', persuasion: 'Persuasion',
}

// --- Traits ----------------------------------------------------------------

/** Maximum editable personality-trait rows on the Story step. */
export const MAX_TRAITS = 8

// --- Quick build ------------------------------------------------------------

/** Deterministic placeholder names used by Quick Build when the name is empty. */
export const QUICK_BUILD_NAMES: Record<string, string> = {
  Barbarian: 'Kara Stonefist',
  Bard: 'Lyra Quill',
  Cleric: 'Brother Aldric',
  Druid: 'Rowan Thistlewood',
  Fighter: 'Dain Ironvale',
  Monk: 'Shen Quietstep',
  Paladin: 'Seren Dawnbringer',
  Ranger: 'Faelan Hawkeye',
  Rogue: 'Nyx Quickfinger',
  Sorcerer: 'Ember Vael',
  Warlock: 'Morrigan Blackthorn',
  Wizard: 'Alaric Spellwind',
}

/** The Quick Build name for a class, with a generic fallback. */
export const quickBuildName = (charClass: string): string =>
  QUICK_BUILD_NAMES[charClass] ?? 'Aventine'
