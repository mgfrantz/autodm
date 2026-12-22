/**
 * Wizard step 1 — Identity: name, race, optional portrait, alignment.
 *
 * All controls are native buttons/inputs grouped in fieldsets so the step
 * stays keyboard- and screen-reader-accessible. Race and alignment use
 * aria-pressed toggle buttons; the portrait picker is a real radio group.
 */

import PortraitPicker from './PortraitPicker'
import { RACES } from './wizardData'
import type { FormUpdate, CharacterForm, WizardErrors } from './wizardData'
import type { AlignmentSummary } from '../../types'

// Tailwind text-color class per morals axis for the alignment grid.
const MORALS_COLOR: Record<string, string> = {
  good: 'text-leaf-400',
  neutral: 'text-parchment-300',
  evil: 'text-blood-400',
}

interface IdentityStepProps {
  form: CharacterForm
  update: FormUpdate
  portrait: string | null
  onPortrait: (id: string | null) => void
  alignments: AlignmentSummary[]
  errors: WizardErrors
}

export default function IdentityStep({
  form,
  update,
  portrait,
  onPortrait,
  alignments,
  errors,
}: IdentityStepProps) {
  const selectedAlignment = alignments.find((a) => a.id === form.alignment)

  return (
    <div className="space-y-6">
      {/* Name */}
      <div>
        <label htmlFor="cc-name" className="block text-parchment-300 mb-1 font-semibold">
          Character Name <span aria-hidden="true" className="text-blood-400">*</span>
        </label>
        <input
          id="cc-name"
          className="input-field w-full"
          value={form.name}
          onChange={(e) => update('name', e.target.value)}
          placeholder="Enter your hero's name..."
          autoComplete="off"
          maxLength={80}
          aria-required="true"
          aria-invalid={errors.name ? true : undefined}
          aria-describedby={errors.name ? 'cc-name-error' : 'cc-name-hint'}
        />
        {errors.name ? (
          <p id="cc-name-error" role="alert" className="text-blood-400 text-sm mt-1.5">
            {errors.name}
          </p>
        ) : (
          <p id="cc-name-hint" className="text-parchment-500 text-xs mt-1.5">
            This name carries through your campaign record and the Dungeon Master&apos;s narration.
          </p>
        )}
      </div>

      {/* Race */}
      <fieldset>
        <legend className="text-parchment-300 mb-2 font-semibold">Race</legend>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          {RACES.map((r) => {
            const selected = form.race === r
            return (
              <button
                key={r}
                type="button"
                aria-pressed={selected}
                onClick={() => update('race', r)}
                className={`py-2 px-1 min-h-[2.5rem] rounded-lg text-sm transition-all duration-200
                  ${selected
                    ? 'bg-gold-900 border-gold-500 text-gold-200 ring-1 ring-inset ring-gold-500'
                    : 'bg-parchment-700 text-parchment-300 hover:bg-parchment-600 hover:-translate-y-0.5'}`}
              >
                {r}
              </button>
            )
          })}
        </div>
      </fieldset>

      <PortraitPicker selected={portrait} onSelect={onPortrait} />

      {/* Alignment */}
      <fieldset>
        <legend className="text-parchment-300 mb-1 font-semibold">Alignment</legend>
        <p className="text-parchment-500 text-xs mb-2">
          The classic nine alignments. This shapes how the DM portrays your hero and how the world reacts.
        </p>
        <div className="grid grid-cols-3 gap-1.5 sm:gap-2">
          {alignments.map((a) => {
            const selected = form.alignment === a.id
            return (
              <button
                key={a.id}
                type="button"
                aria-pressed={selected}
                onClick={() => update('alignment', a.id)}
                title={a.description}
                className={`flex flex-col items-center justify-center py-2 px-1 min-h-[3.25rem] rounded-lg text-center transition-all duration-200 border
                  ${selected
                    ? 'bg-gold-900 border-gold-500 text-gold-200 ring-1 ring-inset ring-gold-500'
                    : 'bg-parchment-800/60 text-parchment-400 border-parchment-700/40 hover:bg-parchment-700 hover:-translate-y-0.5'}`}
              >
                <span className={`font-fantasy text-sm sm:text-base ${selected ? 'text-parchment-50' : MORALS_COLOR[a.morals] ?? 'text-parchment-300'}`}>
                  {a.abbreviation}
                </span>
                <span className="text-[10px] sm:text-xs leading-tight mt-0.5">
                  {a.name === 'True Neutral' ? 'Neutral' : a.name.split(' ').length === 2 ? a.name.split(' ')[0] : 'Neutral'}
                </span>
              </button>
            )
          })}
        </div>
        {selectedAlignment && (
          <p className="text-parchment-400 text-xs mt-2 italic leading-relaxed">
            <span className={`font-semibold not-italic ${MORALS_COLOR[selectedAlignment.morals] ?? 'text-parchment-300'}`}>
              {selectedAlignment.name}.
            </span>{' '}
            {selectedAlignment.description}
          </p>
        )}
      </fieldset>
    </div>
  )
}
