/**
 * The persistent character summary ("campaign record").
 *
 * Rendered once by the wizard shell and visible on every step: a compact
 * two-line strip on phones and tablets, a full sticky sidebar card on large
 * screens. It is informational only — plain text, no live regions, and
 * aside-labelled so screen-reader users can skip it.
 */

import PortraitGlyph, { portraitLabel } from './PortraitArt'
import { CLASS_PROFILES, ABILITIES, abilityModifier, formatModifier } from './wizardData'
import { STAT_BUDGET } from '../../utils/statRecommend'
import type { AlignmentSummary } from '../../types'
import type { CharacterForm } from './wizardData'

interface WizardSummaryProps {
  form: CharacterForm
  portrait: string | null
  alignments: AlignmentSummary[]
  spent: number
  overBudget: boolean
}

export default function WizardSummary({ form, portrait, alignments, spent, overBudget }: WizardSummaryProps) {
  const alignment = alignments.find((a) => a.id === form.alignment)
  const profile = CLASS_PROFILES[form.char_class]

  return (
    <aside aria-label="Character summary" className="panel p-3 sm:p-4 animate-slide-up">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-fantasy text-xs sm:text-sm tracking-wide text-gold-400 uppercase">Campaign Record</h2>
        <span
          className={`text-xs tabular-nums ${overBudget ? 'text-blood-400 font-semibold' : 'text-parchment-500'}`}
          aria-label={`Ability points ${spent} of ${STAT_BUDGET}`}
        >
          {spent}/{STAT_BUDGET}
          {overBudget && <span aria-hidden="true"> ⚠</span>}
        </span>
      </div>
      <div aria-hidden="true" className="mt-1 mb-2 h-px bg-gradient-to-r from-gold-500/50 via-gold-500/20 to-transparent" />

      <div className="flex items-center gap-3">
        {portrait ? (
          <PortraitGlyph
            id={portrait}
            className="hidden sm:block h-14 w-14 shrink-0 rounded-lg bg-parchment-900 border border-parchment-700"
          />
        ) : (
          <span
            aria-hidden="true"
            className="hidden sm:flex h-14 w-14 shrink-0 items-center justify-center rounded-lg border border-parchment-700 bg-parchment-900 font-fantasy text-2xl text-parchment-600"
          >
            ✦
          </span>
        )}
        <div className="min-w-0">
          <p className="font-fantasy text-parchment-200 truncate">
            {form.name.trim() || <span className="italic text-parchment-500">Unnamed hero</span>}
          </p>
          <p className="text-xs text-parchment-400 truncate">
            {form.race} {form.char_class}
            {profile && <span className="text-parchment-600"> · {profile.primary}</span>}
          </p>
        </div>
      </div>

      <dl className="hidden lg:block mt-3 space-y-1 text-xs">
        <div className="flex gap-1">
          <dt className="text-parchment-500 shrink-0">Background:</dt>
          <dd className="text-parchment-300 truncate">{form.background}</dd>
        </div>
        <div className="flex gap-1">
          <dt className="text-parchment-500 shrink-0">Alignment:</dt>
          <dd className="text-parchment-300 truncate">{alignment ? alignment.name : form.alignment}</dd>
        </div>
      </dl>

      {/* Cryptic shorthand for the eye; full labels for screen readers. */}
      <p aria-hidden="true" className="hidden lg:block mt-3 border-t border-parchment-700/60 pt-3 text-[11px] leading-relaxed text-parchment-500">
        {portrait
          ? <>Portrait: <span className="text-parchment-400">{portraitLabel(portrait)}</span> (decorative)</>
          : <>Str {formatModifier(abilityModifier(form.strength))} · Dex {formatModifier(abilityModifier(form.dexterity))} · Con {formatModifier(abilityModifier(form.constitution))}
            {' '}· Int {formatModifier(abilityModifier(form.intelligence))} · Wis {formatModifier(abilityModifier(form.wisdom))} · Cha {formatModifier(abilityModifier(form.charisma))}</>}
      </p>
      <p className="sr-only">
        {portrait && `Portrait: ${portraitLabel(portrait)}, decorative. `}
        {ABILITIES.map(({ key, label }) => `${label} ${form[key]}, modifier ${formatModifier(abilityModifier(form[key]))}.`).join(' ')}
      </p>
    </aside>
  )
}
