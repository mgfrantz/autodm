import { useState } from 'react'
import Icon from './Icon'

interface DiceTrayProps {
  onLogRoll?: (text: string) => void
}

type RollMode = 'normal' | 'adv' | 'dis'

const DICE = [20, 12, 10, 8, 6, 4] as const

interface TrayResult {
  sides: number
  rolls: number[]
  kept: number
  mode: RollMode
  text: string
}

function rollDie(sides: number): number {
  return Math.floor(Math.random() * sides) + 1
}

export default function DiceTray({ onLogRoll }: DiceTrayProps) {
  const [mode, setMode] = useState<RollMode>('normal')
  const [result, setResult] = useState<TrayResult | null>(null)

  const handleRoll = (sides: number) => {
    const r1 = rollDie(sides)
    if (sides === 20 && mode !== 'normal') {
      const r2 = rollDie(sides)
      const kept = mode === 'adv' ? Math.max(r1, r2) : Math.min(r1, r2)
      const tag = mode === 'adv' ? 'adv' : 'dis'
      setResult({
        sides,
        rolls: [r1, r2],
        kept,
        mode,
        text: `1d20 (${tag}: ${r1}, ${r2}) → ${kept}`,
      })
    } else {
      setResult({
        sides,
        rolls: [r1],
        kept: r1,
        mode: 'normal',
        text: `1d${sides} → ${r1}`,
      })
    }
  }

  const isCrit20 = result?.sides === 20 && result.kept === 20
  const isCrit1 = result?.sides === 20 && result.kept === 1

  return (
    <section
      aria-label="Quick Dice Tray"
      className="rounded border border-outline-variant bg-surface-low p-3.5 flex flex-col gap-2.5"
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 font-title text-sm font-bold text-on-surface">
          <Icon name="d20" size={16} className="text-primary" />
          Dice Tray
        </h3>
        <div className="inline-flex rounded border border-outline-variant bg-surface-lowest overflow-hidden text-[11px] font-bold">
          {(['normal', 'adv', 'dis'] as const).map((m) => (
            <button
              key={m}
              type="button"
              aria-pressed={mode === m}
              onClick={() => setMode(m)}
              className={`px-2 py-0.5 transition-colors duration-state-change ${
                mode === m
                  ? 'bg-primary text-on-primary'
                  : 'text-on-surface-variant hover:bg-surface-low hover:text-on-surface'
              }`}
            >
              {m === 'normal' ? '1d' : m === 'adv' ? 'Adv' : 'Dis'}
            </button>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-3 sm:grid-cols-6 lg:grid-cols-3 gap-1.5">
        {DICE.map((sides) => (
          <button
            key={sides}
            type="button"
            onClick={() => handleRoll(sides)}
            className="rounded border border-outline-variant bg-surface-lowest py-1.5 font-mono text-xs font-semibold text-on-surface hover:border-primary hover:text-primary transition-colors duration-state-change tabular-nums"
          >
            d{sides}
          </button>
        ))}
      </div>

      <div className="flex items-center justify-between gap-2 rounded border border-outline-variant bg-surface-lowest px-2.5 py-2 min-h-[2.25rem]">
        <span
          role="status"
          className={`font-mono text-xs font-semibold tabular-nums ${
            isCrit20
              ? 'text-success'
              : isCrit1
              ? 'text-secondary'
              : result
              ? 'text-primary'
              : 'text-on-surface-variant'
          }`}
        >
          {result
            ? `${result.text}${isCrit20 ? ' · Crit!' : isCrit1 ? ' · Nat 1' : ''}`
            : 'Ready to roll'}
        </span>
        {result && onLogRoll && (
          <button
            type="button"
            onClick={() => onLogRoll(`Rolled ${result.text}`)}
            className="text-[11px] font-bold text-primary hover:underline shrink-0"
          >
            Log
          </button>
        )}
      </div>
    </section>
  )
}
