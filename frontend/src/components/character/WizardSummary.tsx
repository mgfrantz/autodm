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
    <aside aria-label="Character summary" className="panel p-3.5 sm:p-4 animate-slide-up">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-title text-xs font-bold tracking-wider text-primary uppercase">Campaign Record</h2>
        <span
          className={`font-mono text-xs font-semibold tabular-nums ${overBudget ? 'text-secondary' : 'text-on-surface-variant'}`}
          aria-label={`Ability points ${spent} of ${STAT_BUDGET}`}
        >
          {spent}/{STAT_BUDGET}
          {overBudget && <span aria-hidden="true"> !</span>}
        </span>
      </div>
      <div aria-hidden="true" className="mt-1.5 mb-3 h-px bg-outline-variant" />

      <div className="flex items-center gap-3">
        {portrait ? (
          <div className="hidden sm:flex h-14 w-14 shrink-0 items-center justify-center rounded border border-outline-variant bg-[#171B1B] p-1">
            <PortraitGlyph id={portrait} className="h-12 w-12" />
          </div>
        ) : (
          <span
            aria-hidden="true"
            className="hidden sm:flex h-14 w-14 shrink-0 items-center justify-center rounded border border-outline-variant bg-surface-low font-headline text-2xl text-primary"
          >
            ✦
          </span>
        )}
        <div className="min-w-0">
          <p className="font-headline text-xl font-bold text-on-surface truncate">
            {form.name.trim() || <span className="italic text-on-surface-variant font-normal">Unnamed hero</span>}
          </p>
          <p className="text-xs text-on-surface-variant truncate">
            {form.race} {form.char_class}
            {profile && <span> · {profile.primary}</span>}
          </p>
        </div>
      </div>

      <dl className="hidden lg:block mt-3 space-y-1 text-xs border-t border-outline-variant/60 pt-2.5">
        <div className="flex gap-1.5">
          <dt className="text-on-surface-variant shrink-0">Background:</dt>
          <dd className="text-on-surface font-semibold truncate">{form.background}</dd>
        </div>
        <div className="flex gap-1.5">
          <dt className="text-on-surface-variant shrink-0">Alignment:</dt>
          <dd className="text-on-surface font-semibold truncate">{alignment ? alignment.name : form.alignment}</dd>
        </div>
      </dl>

      <p aria-hidden="true" className="hidden lg:block mt-3 border-t border-outline-variant/60 pt-2.5 font-mono text-[11px] leading-relaxed text-on-surface-variant tabular-nums">
        {portrait
          ? <>Portrait: <span className="text-on-surface">{portraitLabel(portrait)}</span> (decorative)</>
          : <>STR {formatModifier(abilityModifier(form.strength))} · DEX {formatModifier(abilityModifier(form.dexterity))} · CON {formatModifier(abilityModifier(form.constitution))}
            {' '}· INT {formatModifier(abilityModifier(form.intelligence))} · WIS {formatModifier(abilityModifier(form.wisdom))} · CHA {formatModifier(abilityModifier(form.charisma))}</>}
      </p>
      <p className="sr-only">
        {portrait && `Portrait: ${portraitLabel(portrait)}, decorative. `}
        {ABILITIES.map(({ key, label }) => `${label} ${form[key]}, modifier ${formatModifier(abilityModifier(form[key]))}.`).join(' ')}
      </p>
    </aside>
  )
}
