/**
 * Optional portrait picker for the wizard's Identity step.
 *
 * The portraits are decorative, local illustrations (see PortraitArt) —
 * the selection is never sent to the backend. Accessibility model: a
 * real radio group (native inputs, visually hidden but focusable) whose
 * labels carry the text; the SVG glyphs inside are aria-hidden.
 */

import PortraitGlyph, { PORTRAIT_OPTIONS } from './PortraitArt'

interface PortraitPickerProps {
  /** Selected portrait style id, or null for "no portrait". */
  selected: string | null
  onSelect: (id: string | null) => void
}

const NONE = '__none__'

export default function PortraitPicker({ selected, onSelect }: PortraitPickerProps) {
  return (
    <fieldset>
      <legend className="text-parchment-300 mb-1 font-semibold">Portrait (optional)</legend>
      <p className="text-parchment-500 text-xs mb-3 leading-relaxed">
        A decorative keepsake for your campaign record — purely visual, saved with your
        notes rather than your hero&apos;s mechanics.
      </p>
      <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
        {PORTRAIT_OPTIONS.map((p) => {
          const isSelected = selected === p.id
          return (
            <label
              key={p.id}
              className="relative block cursor-pointer"
            >
              <input
                type="radio"
                name="cc-portrait"
                value={p.id}
                checked={isSelected}
                onChange={() => onSelect(p.id)}
                className="peer sr-only"
              />
              <span className="flex flex-col items-center gap-1.5 rounded-lg border border-parchment-700/60 bg-parchment-800/60 p-2 transition-all duration-200
                peer-checked:border-gold-500 peer-checked:bg-arcane-900/30 peer-checked:shadow-md peer-checked:shadow-black/30
                peer-hover:border-parchment-600 peer-focus-visible:ring-2 peer-focus-visible:ring-arcane-400"
              >
                <PortraitGlyph
                  id={p.id}
                  className="h-12 w-12 rounded-md bg-parchment-900"
                />
                <span className="text-[10px] sm:text-xs text-parchment-300 leading-tight text-center">{p.label}</span>
              </span>
            </label>
          )
        })}
        <label className="relative block cursor-pointer">
          <input
            type="radio"
            name="cc-portrait"
            value={NONE}
            checked={selected === null}
            onChange={() => onSelect(null)}
            className="peer sr-only"
          />
          <span className="flex flex-col items-center justify-center gap-1.5 h-full min-h-[86px] rounded-lg border border-parchment-700/60 bg-parchment-800/40 p-2 transition-all duration-200
            peer-checked:border-gold-500 peer-checked:bg-arcane-900/30
            peer-hover:border-parchment-600 peer-focus-visible:ring-2 peer-focus-visible:ring-arcane-400"
          >
            <span aria-hidden="true" className="font-fantasy text-xl text-parchment-500">—</span>
            <span className="text-[10px] sm:text-xs text-parchment-400 leading-tight text-center">No portrait</span>
          </span>
        </label>
      </div>
    </fieldset>
  )
}
