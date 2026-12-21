import { InlineIcon } from '../Icon'
/**
 * Wizard step 4 — Story & Review: backstory, editable traits, ideals/bonds/
 * flaws, DSPy flavour generation, and a read-back review of every choice.
 *
 * Traits are editable from the very first render (the form seeds one empty
 * row) and can be added or removed up to MAX_TRAITS. The review block is a
 * definition list with per-section edit shortcuts back to earlier steps.
 */

import { ABILITIES, MAX_TRAITS, abilityModifier, formatModifier } from './wizardData'
import type { CharacterForm, FormUpdate } from './wizardData'
import { portraitLabel } from './PortraitArt'
import type { AlignmentSummary } from '../../types'

interface StoryStepProps {
  form: CharacterForm
  update: FormUpdate
  portrait: string | null
  alignments: AlignmentSummary[]
  generating: boolean
  genError: string | null
  onGenerate: () => void
  onEditStep: (index: number) => void
}

export default function StoryStep({
  form,
  update,
  portrait,
  alignments,
  generating,
  genError,
  onGenerate,
  onEditStep,
}: StoryStepProps) {
  const traits = form.personality_traits
  const alignment = alignments.find((a) => a.id === form.alignment)

  const setTrait = (index: number, value: string) =>
    update('personality_traits', traits.map((t, i) => (i === index ? value : t)))

  const addTrait = () => {
    if (traits.length < MAX_TRAITS) update('personality_traits', [...traits, ''])
  }

  const removeTrait = (index: number) => {
    if (traits.length > 1) update('personality_traits', traits.filter((_, i) => i !== index))
  }

  return (
    <div className="space-y-6">
      {/* Generate flavour */}
      <div>
        <button
          type="button"
          className="btn-primary w-full"
          onClick={onGenerate}
          disabled={generating}
        >
          {generating ? 'Generating…' : <><InlineIcon name="sparkles" /> Generate Character</>}
        </button>
        <p className="text-parchment-500 text-xs mt-2">
          Summons a name, backstory, and personality from the Dungeon Master&apos;s well. Everything stays editable.
        </p>
        {genError && (
          <p role="alert" className="text-blood-400 text-sm mt-2">{genError}</p>
        )}
      </div>

      <div aria-hidden="true" className="h-px bg-gradient-to-r from-transparent via-parchment-700 to-transparent" />

      {/* Backstory */}
      <div>
        <label htmlFor="cc-backstory" className="block text-parchment-300 mb-2 font-semibold">
          Backstory <span className="text-parchment-500 font-normal text-xs">(optional)</span>
        </label>
        <textarea
          id="cc-backstory"
          className="input-field w-full h-40 resize-y"
          value={form.backstory}
          onChange={(e) => update('backstory', e.target.value)}
          placeholder="Where did your hero come from? What drives them? This will influence the campaign..."
        />
        <p className="text-parchment-500 text-xs mt-2">
          The more detail you provide, the more personalized your adventure will be.
        </p>
      </div>

      {/* Personality traits */}
      <div>
        <div className="flex items-center justify-between gap-2 mb-2">
          <span id="cc-traits-label" className="text-parchment-300 font-semibold">Personality Traits</span>
          <span className="text-parchment-500 text-xs">{traits.length} / {MAX_TRAITS}</span>
        </div>
        <ul aria-labelledby="cc-traits-label" className="space-y-2">
          {traits.map((trait, i) => {
            const id = `cc-trait-${i}`
            return (
              <li key={i} className="flex items-center gap-2">
                <label htmlFor={id} className="sr-only">Personality trait {i + 1}</label>
                <input
                  id={id}
                  className="input-field flex-1 min-w-0"
                  value={trait}
                  onChange={(e) => setTrait(i, e.target.value)}
                  placeholder={`Personality trait ${i + 1}`}
                  maxLength={200}
                />
                <button
                  type="button"
                  onClick={() => removeTrait(i)}
                  disabled={traits.length <= 1}
                  aria-label={`Remove personality trait ${i + 1}`}
                  className="shrink-0 h-9 w-9 rounded-lg bg-parchment-700 text-parchment-300 hover:bg-blood-700 hover:text-parchment-50 disabled:opacity-40 disabled:hover:bg-parchment-700 transition-colors"
                >
                  <span aria-hidden="true">×</span>
                </button>
              </li>
            )
          })}
        </ul>
        <button
          type="button"
          onClick={addTrait}
          disabled={traits.length >= MAX_TRAITS}
          className="text-xs mt-2 px-3 py-1.5 rounded-lg bg-parchment-700 text-parchment-300 hover:bg-parchment-600 disabled:opacity-40 transition-colors"
        >
          + Add trait
        </button>
      </div>

      {/* Ideal / Bond / Flaw */}
      {([
        ['ideal', 'Ideal', 'A core ideal your character holds dear'],
        ['bond', 'Bond', 'A bond linking your character to the world'],
        ['flaw', 'Flaw', 'A flaw or weakness'],
      ] as const).map(([key, label, placeholder]) => (
        <div key={key}>
          <label htmlFor={`cc-${key}`} className="block text-parchment-300 mb-2 font-semibold">{label}</label>
          <input
            id={`cc-${key}`}
            className="input-field w-full"
            value={form[key]}
            onChange={(e) => update(key, e.target.value)}
            placeholder={placeholder}
          />
        </div>
      ))}

      {/* Review */}
      <section
        aria-labelledby="cc-review-heading"
        className="rounded-lg border border-gold-500/30 bg-parchment-900/40 p-4"
      >
        <h3 id="cc-review-heading" className="font-fantasy text-gold-400 text-base mb-3">
          Review Your Hero
        </h3>
        <dl className="grid gap-x-4 gap-y-2 text-sm sm:grid-cols-2">
          <div className="flex gap-1 min-w-0">
            <dt className="text-parchment-500 shrink-0">Name:</dt>
            <dd className="text-parchment-200 truncate">{form.name.trim() || '—'}</dd>
          </div>
          <div className="flex gap-1 min-w-0">
            <dt className="text-parchment-500 shrink-0">Race:</dt>
            <dd className="text-parchment-200">{form.race}</dd>
          </div>
          <div className="flex gap-1 min-w-0">
            <dt className="text-parchment-500 shrink-0">Class:</dt>
            <dd className="text-parchment-200">{form.char_class}</dd>
          </div>
          <div className="flex gap-1 min-w-0">
            <dt className="text-parchment-500 shrink-0">Background:</dt>
            <dd className="text-parchment-200 truncate">{form.background}</dd>
          </div>
          <div className="flex gap-1 min-w-0">
            <dt className="text-parchment-500 shrink-0">Alignment:</dt>
            <dd className="text-parchment-200">{alignment ? alignment.name : form.alignment}</dd>
          </div>
          <div className="flex gap-1 min-w-0">
            <dt className="text-parchment-500 shrink-0">Portrait:</dt>
            <dd className="text-parchment-200 truncate">{portrait ? portraitLabel(portrait) : 'None'}</dd>
          </div>
          <div className="sm:col-span-2">
            <dt className="text-parchment-500">Abilities:</dt>
            <dd className="mt-1 grid grid-cols-3 sm:grid-cols-6 gap-1.5">
              {ABILITIES.map(({ key, label }) => (
                <span key={key} className="rounded bg-parchment-800/80 px-1.5 py-1 text-center">
                  <span className="block text-[10px] uppercase tracking-wide text-parchment-500">{label.slice(0, 3)}</span>
                  <span className="font-fantasy text-parchment-200">{form[key]}</span>{' '}
                  <span className="text-xs text-parchment-400">{formatModifier(abilityModifier(form[key]))}</span>
                </span>
              ))}
            </dd>
          </div>
        </dl>

        <div className="flex flex-wrap gap-2 mt-4">
          <button type="button" onClick={() => onEditStep(0)} className="text-xs px-3 py-1.5 rounded-lg bg-parchment-700 text-parchment-300 hover:bg-parchment-600 transition-colors">
            Edit identity
          </button>
          <button type="button" onClick={() => onEditStep(1)} className="text-xs px-3 py-1.5 rounded-lg bg-parchment-700 text-parchment-300 hover:bg-parchment-600 transition-colors">
            Edit calling
          </button>
          <button type="button" onClick={() => onEditStep(2)} className="text-xs px-3 py-1.5 rounded-lg bg-parchment-700 text-parchment-300 hover:bg-parchment-600 transition-colors">
            Edit abilities
          </button>
        </div>
      </section>
    </div>
  )
}
