/**
 * The wizard's step indicator: an ordered list of buttons that let the
 * player jump between steps (state is preserved by the parent, so free
 * navigation is safe). The active step carries aria-current="step" and
 * each button announces "Step N of M — Title" to screen readers.
 */

export interface WizardStepDef {
  id: string
  title: string
}

interface WizardStepperProps {
  steps: WizardStepDef[]
  current: number
  onGo: (index: number) => void
}

export default function WizardStepper({ steps, current, onGo }: WizardStepperProps) {
  return (
    <nav aria-label="Character creation steps" className="mb-4 sm:mb-6">
      <ol className="grid grid-flow-col auto-cols-fr gap-1 sm:gap-2">
        {steps.map((s, i) => {
          const active = i === current
          const done = i < current
          return (
            <li key={s.id} className="min-w-0">
              <button
                type="button"
                onClick={() => onGo(i)}
                aria-current={active ? 'step' : undefined}
                className={`w-full flex flex-col items-center gap-0.5 rounded-lg py-2 px-1 text-center border transition-all duration-200
                  ${active
                    ? 'bg-gold-900 border-gold-500 text-gold-200 ring-1 ring-inset ring-gold-500'
                    : done
                      ? 'bg-parchment-800/70 border-parchment-700 text-parchment-300 hover:border-gold-500 hover:text-gold-400'
                      : 'bg-parchment-800/40 border-parchment-700/60 text-parchment-500 hover:bg-parchment-800 hover:border-parchment-600'}`}
              >
                <span aria-hidden="true" className={`font-fantasy text-sm sm:text-base leading-none ${done ? 'text-gold-400' : ''}`}>
                  {done ? '✓' : i + 1}
                </span>
                <span className="text-[10px] sm:text-xs leading-tight">{s.title}</span>
                <span className="sr-only">Step {i + 1} of {steps.length}{active ? ', current step' : done ? ', completed' : ''}</span>
              </button>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
