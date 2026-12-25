import { useEffect, useState } from 'react'
import {
  getCharacter,
  getSavingThrowProficiencies,
  getSkills,
  rollSavingThrow,
  rollSkillCheck,
} from '../stores/api'
import type {
  Character,
  EquipmentCombatStats,
  SavingThrowProficienciesResponse,
  SkillsResponse,
} from '../types'
import Icon from './Icon'
import InventoryPanel from './InventoryPanel'

interface CharacterSheetWorkspaceProps {
  characterId: number
  fallbackName: string
  fallbackRace: string
  fallbackClass: string
  fallbackLevel: number
  fallbackHp: number
  fallbackMaxHp: number
  fallbackBackground?: string | null
  fallbackAlignment?: string | null
  conditions?: string[]
  equipmentStats: EquipmentCombatStats | null
  onHpOrGearChange: () => void | Promise<void>
  onOpenPanel: (panel: 'spells' | 'feats' | 'subclass' | 'background' | 'alignment' | 'languages') => void
}

const ABILITIES = [
  { key: 'strength', abbr: 'STR', label: 'Strength' },
  { key: 'dexterity', abbr: 'DEX', label: 'Dexterity' },
  { key: 'constitution', abbr: 'CON', label: 'Constitution' },
  { key: 'intelligence', abbr: 'INT', label: 'Intelligence' },
  { key: 'wisdom', abbr: 'WIS', label: 'Wisdom' },
  { key: 'charisma', abbr: 'CHA', label: 'Charisma' },
] as const

const abilityMod = (score: number) => Math.floor((score - 10) / 2)
const fmtMod = (n: number) => (n >= 0 ? `+${n}` : `${n}`)
const titleCase = (s: string) => s.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
const profBonus = (level: number) => Math.floor((Math.max(1, level) - 1) / 4) + 2

export default function CharacterSheetWorkspace({
  characterId,
  fallbackName,
  fallbackRace,
  fallbackClass,
  fallbackLevel,
  fallbackHp,
  fallbackMaxHp,
  fallbackBackground,
  fallbackAlignment,
  conditions = [],
  equipmentStats,
  onHpOrGearChange,
  onOpenPanel,
}: CharacterSheetWorkspaceProps) {
  const [character, setCharacter] = useState<Character | null>(null)
  const [skills, setSkills] = useState<SkillsResponse | null>(null)
  const [saves, setSaves] = useState<SavingThrowProficienciesResponse | null>(null)
  const [rollReadout, setRollReadout] = useState('Click any ability, save, or skill to roll')
  const [rolling, setRolling] = useState(false)

  useEffect(() => {
    let cancelled = false
    Promise.all([
      getCharacter(characterId).catch(() => null),
      getSkills(characterId).catch(() => null),
      getSavingThrowProficiencies(characterId).catch(() => null),
    ]).then(([charRes, skillsRes, savesRes]) => {
      if (cancelled) return
      if (charRes) setCharacter(charRes)
      if (skillsRes) setSkills(skillsRes)
      if (savesRes) setSaves(savesRes)
    })
    return () => {
      cancelled = true
    }
  }, [characterId, fallbackHp, fallbackMaxHp, fallbackLevel])

  const name = character?.name ?? fallbackName
  const race = character?.race ?? fallbackRace
  const charClass = character?.char_class ?? fallbackClass
  const level = character?.level ?? fallbackLevel
  const hp = fallbackHp
  const maxHp = fallbackMaxHp
  const ac = equipmentStats?.armor_class ?? character?.armor_class ?? 10
  const speed = character?.speed ?? 30
  const dexMod = character ? abilityMod(character.dexterity) : 0
  const pb = profBonus(level)
  const bg = character?.background ?? fallbackBackground
  const align = character?.alignment ?? fallbackAlignment

  const rollAbility = (label: string, score: number) => {
    const mod = abilityMod(score)
    const die = Math.floor(Math.random() * 20) + 1
    setRollReadout(`${label} check: 1d20(${die}) ${mod >= 0 ? '+' : '−'} ${Math.abs(mod)} = ${die + mod}`)
  }

  const handleSaveRoll = async (ability: string, label: string) => {
    if (rolling) return
    setRolling(true)
    try {
      const res = await rollSavingThrow(characterId, ability, 13, false, false, conditions)
      setRollReadout(`${label} save: ${res.roll} = ${res.total} (DC ${res.dc} ${res.success ? 'Pass' : 'Fail'})`)
    } catch {
      const score = character ? character[ability as keyof Pick<Character, 'strength' | 'dexterity' | 'constitution' | 'intelligence' | 'wisdom' | 'charisma'>] : 10
      rollAbility(`${label} save`, score)
    } finally {
      setRolling(false)
    }
  }

  const handleSkillRoll = async (skill: string) => {
    if (rolling) return
    setRolling(true)
    try {
      const res = await rollSkillCheck(characterId, skill, 15, false, false)
      setRollReadout(`${titleCase(skill)}: ${res.roll} = ${res.total} (DC ${res.dc} ${res.success ? 'Pass' : 'Fail'})`)
    } catch {
      setRollReadout(`Could not roll ${titleCase(skill)}.`)
    } finally {
      setRolling(false)
    }
  }

  return (
    <div className="flex flex-col gap-5 view-enter">
      {/* Live Roll Banner */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-outline-variant pb-4">
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" onClick={() => onOpenPanel('spells')} className="btn-secondary text-xs px-3 py-1.5">
            <Icon name="wand" size={14} className="text-primary" /> Spellbook
          </button>
          <button type="button" onClick={() => onOpenPanel('feats')} className="btn-secondary text-xs px-3 py-1.5">
            <Icon name="star" size={14} className="text-primary" /> Feats &amp; ASI
          </button>
          <button type="button" onClick={() => onOpenPanel('subclass')} className="btn-secondary text-xs px-3 py-1.5">
            <Icon name="sword" size={14} className="text-primary" /> Subclass
          </button>
          <button type="button" onClick={() => onOpenPanel('background')} className="btn-secondary text-xs px-3 py-1.5">
            <Icon name="user" size={14} className="text-primary" /> Origin
          </button>
          <button type="button" onClick={() => onOpenPanel('alignment')} className="btn-secondary text-xs px-3 py-1.5">
            <Icon name="compass" size={14} className="text-primary" /> Alignment
          </button>
          <button type="button" onClick={() => onOpenPanel('languages')} className="btn-secondary text-xs px-3 py-1.5">
            <Icon name="chat" size={14} className="text-primary" /> Tongues
          </button>
        </div>

        <div className="flex items-center gap-2 rounded border border-outline-variant bg-surface-low px-3 py-1.5">
          <Icon name="d20" size={16} className="text-primary shrink-0" />
          <span role="status" className="font-mono text-xs sm:text-sm font-semibold text-on-surface tabular-nums">
            {rollReadout}
          </span>
        </div>
      </div>

      {/* Hero Identity & Core Metrics */}
      <section aria-label="Character Overview" className="panel flex flex-wrap items-center justify-between gap-5">
        <div className="flex items-center gap-4 min-w-0">
          <div className="flex h-14 w-14 shrink-0 items-center justify-center rounded-full bg-primary text-on-primary ring-2 ring-primary ring-offset-2 ring-offset-surface-lowest font-headline text-xl font-bold">
            {name.slice(0, 2).toUpperCase()}
          </div>
          <div className="min-w-0">
            <h1 className="font-headline text-3xl sm:text-4xl font-bold text-on-surface truncate">
              {name}
            </h1>
            <p className="text-sm text-on-surface-variant">
              {race} {charClass} · Level {level}
              {bg ? ` · ${titleCase(bg)}` : ''}
              {align ? ` · ${titleCase(align)}` : ''}
            </p>
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5 w-full sm:w-auto">
          {[
            { label: 'Hit Points', value: `${hp} / ${maxHp}`, tone: 'text-primary' },
            { label: 'Armor Class', value: `${ac}`, tone: 'text-on-surface' },
            { label: 'Initiative', value: fmtMod(dexMod), tone: 'text-on-surface' },
            { label: 'Speed', value: `${speed} ft`, tone: 'text-on-surface' },
            { label: 'Proficiency', value: fmtMod(pb), tone: 'text-on-surface' },
          ].map((stat) => (
            <div
              key={stat.label}
              className="rounded border border-outline-variant bg-surface-low px-3 py-2 flex flex-col"
            >
              <span className="text-[11px] font-bold uppercase tracking-wide text-on-surface-variant">
                {stat.label}
              </span>
              <span className={`font-mono text-sm font-semibold tabular-nums ${stat.tone}`}>
                {stat.value}
              </span>
            </div>
          ))}
        </div>
      </section>

      {/* Two-Column Modular Ledger */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Character Sheet */}
        <section aria-label="Character Sheet" className="lg:col-span-7 flex flex-col gap-5">
          {/* Ability Scores */}
          <div>
            <div className="flex items-center justify-between border-b border-outline-variant pb-1.5 mb-3">
              <h2 className="font-headline text-2xl font-semibold text-on-surface">Ability Scores</h2>
              <span className="text-xs font-bold text-on-surface-variant">Tap to roll check</span>
            </div>
            <div className="grid grid-cols-3 sm:grid-cols-6 gap-2">
              {ABILITIES.map(({ key, abbr, label }) => {
                const score = character ? character[key] : 10
                const mod = abilityMod(score)
                return (
                  <button
                    key={key}
                    type="button"
                    onClick={() => rollAbility(label, score)}
                    className="rounded border border-outline-variant bg-surface-lowest p-2.5 flex flex-col items-center gap-0.5 hover:border-primary hover:bg-surface-low transition-colors duration-state-change"
                  >
                    <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant">
                      {abbr}
                    </span>
                    <span className="font-mono text-lg font-semibold text-primary tabular-nums">
                      {fmtMod(mod)}
                    </span>
                    <span className="font-mono text-xs text-on-surface-variant tabular-nums">
                      {score}
                    </span>
                  </button>
                )
              })}
            </div>
          </div>

          {/* Saving Throws & Skills */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <article className="panel p-4 flex flex-col gap-2">
              <header className="flex items-center justify-between border-b border-outline-variant pb-2">
                <h3 className="font-title text-sm font-bold text-on-surface">Saving Throws</h3>
                <span className="font-mono text-xs text-on-surface-variant tabular-nums">
                  Prof {fmtMod(pb)}
                </span>
              </header>
              <div className="flex flex-col gap-1">
                {ABILITIES.map(({ key, label }) => {
                  const prof = saves?.proficiencies.includes(key) ?? false
                  const bonus = saves?.bonus_by_ability[key] ?? (character ? abilityMod(character[key]) : 0)
                  return (
                    <button
                      key={key}
                      type="button"
                      onClick={() => handleSaveRoll(key, label)}
                      className="flex items-center justify-between rounded px-2 py-1.5 text-sm hover:bg-surface-low transition-colors duration-state-change"
                    >
                      <span className="flex items-center gap-2 text-on-surface">
                        <span
                          aria-hidden="true"
                          className={`inline-block h-2 w-2 rounded-full ${
                            prof ? 'bg-primary' : 'border border-outline-variant'
                          }`}
                        />
                        {label}
                      </span>
                      <span className="font-mono text-xs font-semibold tabular-nums text-primary">
                        {fmtMod(bonus)}
                      </span>
                    </button>
                  )
                })}
              </div>
            </article>

            <article className="panel p-4 flex flex-col gap-2">
              <header className="flex items-center justify-between border-b border-outline-variant pb-2">
                <h3 className="font-title text-sm font-bold text-on-surface">Skills</h3>
                <span className="text-xs font-bold text-on-surface-variant">Click to roll</span>
              </header>
              {skills ? (
                <div className="max-h-72 overflow-y-auto flex flex-col gap-0.5 pr-1">
                  {skills.skills.map((s) => (
                    <button
                      key={s.skill}
                      type="button"
                      onClick={() => handleSkillRoll(s.skill)}
                      className="flex items-center justify-between rounded px-2 py-1 text-xs hover:bg-surface-low transition-colors duration-state-change"
                    >
                      <span className="flex items-center gap-2 text-on-surface truncate">
                        <span
                          aria-hidden="true"
                          className={`inline-block h-2 w-2 rounded-full shrink-0 ${
                            s.expertise
                              ? 'bg-secondary'
                              : s.proficient
                              ? 'bg-primary'
                              : 'border border-outline-variant'
                          }`}
                        />
                        <span className="truncate">{titleCase(s.skill)}</span>
                        <span className="text-[10px] uppercase text-on-surface-variant">
                          {s.ability.slice(0, 3)}
                        </span>
                      </span>
                      <span className="font-mono font-semibold tabular-nums text-primary">
                        {fmtMod(s.modifier)}
                      </span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-on-surface-variant py-4">Loading skills…</p>
              )}
            </article>
          </div>

          {/* Attacks & Loadout */}
          {equipmentStats && (
            <article className="panel p-4 flex flex-col gap-3">
              <header className="flex items-center justify-between border-b border-outline-variant pb-2">
                <h3 className="font-title text-sm font-bold text-on-surface">Attacks &amp; Combat Loadout</h3>
                <span className="font-mono text-xs text-on-surface-variant tabular-nums">
                  AC {equipmentStats.armor_class}
                </span>
              </header>
              {equipmentStats.attacks.length > 0 ? (
                <div className="divide-y divide-outline-variant/60">
                  {equipmentStats.attacks.map((atk, idx) => (
                    <div key={`${atk.name}-${idx}`} className="flex items-center justify-between py-2 text-sm">
                      <span className="flex items-center gap-2 text-on-surface font-medium">
                        <Icon name={atk.ranged ? 'bow' : 'sword'} size={15} className="text-secondary" />
                        {atk.name}
                      </span>
                      <span className="font-mono text-xs font-semibold tabular-nums text-on-surface-variant">
                        {fmtMod(atk.attack_bonus)} ·{' '}
                        {atk.damage_dice_count > 0
                          ? `${atk.damage_dice_count}d${atk.damage_dice_sides}${atk.damage_bonus >= 0 ? '+' : ''}${atk.damage_bonus}`
                          : atk.damage_bonus}{' '}
                        {atk.damage_type}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-on-surface-variant">No weapons equipped.</p>
              )}
            </article>
          )}
        </section>

        {/* Right: Inventory Ledger */}
        <section aria-label="Inventory and Gear" className="lg:col-span-5">
          <div className="panel p-4">
            <h2 className="font-headline text-2xl font-semibold text-on-surface border-b border-outline-variant pb-2 mb-3">
              Inventory &amp; Gear
            </h2>
            <InventoryPanel
              characterId={characterId}
              onHpChange={() => {
                void onHpOrGearChange()
              }}
            />
          </div>
        </section>
      </div>
    </div>
  )
}
