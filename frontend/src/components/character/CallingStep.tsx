/**
 * Wizard step 2 — Calling: class, background (with live preview), quick build.
 *
 * The class grid is a set of aria-pressed toggle buttons; the selected
 * class's identity blurb and primary ability render in a callout below so
 * cards stay readable at 320px. The background select mirrors the backend
 * registry and previews the chosen background's feature, skills, and kit.
 */

import { CLASSES, CLASS_PROFILES } from './wizardData'
import type { CharacterForm, FormUpdate } from './wizardData'
import { SKILL_LABELS } from './wizardData'
import type { BackgroundDetail } from '../../types'

interface CallingStepProps {
  form: CharacterForm
  update: FormUpdate
  backgrounds: string[]
  bgDetail: BackgroundDetail | null
  bgLoading: boolean
  onQuickBuild: () => void
  quickBuildNote: string | null
}

export default function CallingStep({
  form,
  update,
  backgrounds,
  bgDetail,
  bgLoading,
  onQuickBuild,
  quickBuildNote,
}: CallingStepProps) {
  const profile = CLASS_PROFILES[form.char_class]

  return (
    <div className="space-y-6">
      {/* Class */}
      <fieldset>
        <legend className="text-parchment-300 mb-2 font-semibold">Class</legend>
        <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
          {CLASSES.map((c) => {
            const selected = form.char_class === c
            return (
              <button
                key={c}
                type="button"
                aria-pressed={selected}
                onClick={() => update('char_class', c)}
                className={`py-2 px-1 min-h-[2.5rem] rounded-lg text-sm transition-all duration-200
                  ${selected
                    ? 'bg-gold-900 border-gold-500 text-gold-200 ring-1 ring-inset ring-gold-500'
                    : 'bg-parchment-700 text-parchment-300 hover:bg-parchment-600 hover:-translate-y-0.5'}`}
              >
                {c}
              </button>
            )
          })}
        </div>

        {/* Selected class description */}
        {profile && (
          <div className="mt-3 rounded-lg border border-gold-500/30 bg-parchment-900/40 p-3 animate-fade-in">
            <div className="flex items-baseline justify-between gap-2 flex-wrap">
              <h3 className="font-fantasy text-gold-400 text-base">{form.char_class}</h3>
              <span className="text-[11px] uppercase tracking-wide text-parchment-500">
                Primary ability: <span className="text-gold-400">{profile.primary}</span>
              </span>
            </div>
            <p className="text-parchment-400 text-xs mt-1 leading-relaxed">{profile.blurb}</p>
          </div>
        )}
      </fieldset>

      {/* Background */}
      <div>
        <label htmlFor="cc-background" className="block text-parchment-300 mb-2 font-semibold">Background</label>
        <select
          id="cc-background"
          className="input-field w-full"
          value={form.background}
          onChange={(e) => update('background', e.target.value)}
        >
          {backgrounds.map((b) => <option key={b} value={b}>{b}</option>)}
        </select>
      </div>

      {/* Live background preview */}
      {bgLoading ? (
        <div className="text-parchment-500 text-xs italic" role="status">Loading background…</div>
      ) : bgDetail ? (
        <div className="rounded-lg border border-arcane-700/40 bg-arcane-900/20 p-3 space-y-2 animate-fade-in">
          {bgDetail.feature && (
            <div>
              <div className="text-arcane-300 font-semibold text-sm flex items-center gap-1">
                <span aria-hidden="true">✦</span> Feature: {bgDetail.feature.name}
              </div>
              <p className="text-parchment-400 text-xs mt-1 leading-relaxed">{bgDetail.feature.description}</p>
            </div>
          )}
          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs pt-1">
            <span className="text-parchment-300">
              <span className="text-parchment-500">Skills:</span>{' '}
              {bgDetail.skill_proficiencies.map((s) => SKILL_LABELS[s] ?? s).join(', ') || '—'}
            </span>
            {bgDetail.extra_languages > 0 && (
              <span className="text-parchment-300">
                <span className="text-parchment-500">Languages:</span> +{bgDetail.extra_languages} of choice
              </span>
            )}
            <span className="text-gold-400">
              <span className="text-parchment-500">Gold:</span> {bgDetail.equipment_gold} gp
            </span>
          </div>
          {bgDetail.equipment.length > 0 && (
            <div className="text-xs text-parchment-400">
              <span className="text-parchment-500">Equipment:</span>{' '}
              {bgDetail.equipment.map((e) => (e.quantity > 1 ? `${e.name} ×${e.quantity}` : e.name)).join(', ')}
            </div>
          )}
        </div>
      ) : null}

      {/* Quick build */}
      <div className="rounded-lg border border-parchment-700/60 bg-parchment-900/30 p-3">
        <div className="flex flex-col sm:flex-row sm:items-center gap-2 sm:gap-3">
          <button
            type="button"
            onClick={onQuickBuild}
            className="btn-secondary text-sm w-full sm:w-auto"
          >
            ⚡ Quick Build {form.char_class}
          </button>
          <p className="text-parchment-500 text-xs leading-relaxed">
            Applies the recommended ability spread for this class and fills an empty name.
          </p>
        </div>
        <p aria-live="polite" className="text-leaf-400 text-xs mt-2 min-h-[1rem]">
          {quickBuildNote ?? ''}
        </p>
      </div>
    </div>
  )
}
