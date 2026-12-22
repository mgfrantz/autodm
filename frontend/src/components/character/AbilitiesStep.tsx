import { InlineIcon } from '../Icon'
/**
 * Wizard step 3 — Abilities: six sliders under the standard-array budget.
 *
 * Each slider is a native range input with a real <label>, an aria-valuetext
 * that includes the derived modifier, and a visible score/modifier readout.
 * The layout stacks label → slider on small screens and uses a two-column
 * grid from `sm` up, so it stays usable at 320px.
 */

import { ABILITIES, abilityModifier, formatModifier } from './wizardData'
import type { CharacterForm, FormUpdate, WizardErrors } from './wizardData'
import { STANDARD_ARRAY, STAT_BUDGET } from '../../utils/statRecommend'

interface AbilitiesStepProps {
  form: CharacterForm
  update: FormUpdate
  onRecommend: () => void
  spent: number
  overBudget: boolean
  errors: WizardErrors
}

export default function AbilitiesStep({
  form,
  update,
  onRecommend,
  spent,
  overBudget,
  errors,
}: AbilitiesStepProps) {
  const remaining = STAT_BUDGET - spent

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-parchment-400 text-sm">
          Standard Array: {STANDARD_ARRAY.join(', ')} (total {STAT_BUDGET})
        </p>
        <button
          type="button"
          onClick={onRecommend}
          className="text-xs px-3 py-1.5 rounded-lg bg-arcane-700 text-arcane-100 hover:bg-arcane-600 transition-colors"
        >
          <InlineIcon name="target" /> Recommend for {form.char_class}
        </button>
      </div>

      {/* Point budget tracker */}
      <div
        className={`rounded-lg border px-3 py-2 text-sm ${overBudget ? 'border-blood-500/50 bg-blood-900/20 text-blood-400' : 'border-parchment-700/60 bg-parchment-900/30 text-parchment-300'}`}
      >
        <div className="flex items-center gap-2 flex-wrap" aria-live="polite">
          <span>Total Points:</span>
          <span className={`font-fantasy text-lg ${overBudget ? 'text-blood-400' : spent === STAT_BUDGET ? 'text-leaf-400' : 'text-parchment-200'}`}>
            {spent}
          </span>
          <span className="text-parchment-500">/ {STAT_BUDGET}</span>
          {spent === STAT_BUDGET && <span className="text-leaf-400 text-xs">✓ balanced</span>}
          {overBudget && <span className="text-blood-400 text-xs font-semibold">⚠ over budget</span>}
          {spent < STAT_BUDGET && <span className="text-parchment-500 text-xs">({remaining} unused)</span>}
        </div>
        {errors.abilities && (
          <p id="cc-abilities-error" role="alert" className="text-blood-400 text-xs mt-1.5">
            {errors.abilities}
          </p>
        )}
      </div>

      <div className="grid sm:grid-cols-2 gap-x-6 gap-y-4">
        {ABILITIES.map(({ key, label }) => {
          const score = form[key]
          const mod = abilityModifier(score)
          const id = `cc-ability-${key}`
          return (
            <div key={key}>
              <div className="flex items-center justify-between gap-2 mb-1">
                <label htmlFor={id} className="text-parchment-300 font-semibold text-sm sm:text-base">
                  {label}
                </label>
                <span className="flex items-baseline gap-1.5">
                  <output htmlFor={id} className="font-fantasy text-xl text-parchment-200 leading-none">
                    {score}
                  </output>
                  <span className="text-sm text-parchment-400 w-8 text-right">{formatModifier(mod)}</span>
                </span>
              </div>
              <input
                id={id}
                type="range"
                min={3}
                max={20}
                value={score}
                onChange={(e) => update(key, parseInt(e.target.value, 10))}
                className="w-full"
                aria-valuetext={`${score}, modifier ${formatModifier(mod)}`}
                aria-describedby={errors.abilities ? 'cc-abilities-error' : undefined}
              />
            </div>
          )
        })}
      </div>
    </div>
  )
}
