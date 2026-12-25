import { InlineIcon } from '../components/Icon'
import ThemeToggle from '../components/ThemeToggle'
/**
 * Character creation wizard (AutoDM UI phase 4).
 *
 * Four accessible, responsive steps over one preserved form object:
 *   1. Identity  — name, race, optional decorative portrait, alignment
 *   2. Calling   — class (with descriptions), background, quick build
 *   3. Abilities — six scores within the standard-array budget
 *   4. Story     — backstory, traits, ideal/bond/flaw, review, creation
 *
 * The shell owns all state and the backend calls; step components are pure
 * presentational views. The persistent summary sits alongside every step.
 */

import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  createCharacter,
  createStarterCharacter,
  generateCharacterFlavor,
  listBackgrounds,
  getBackground,
  setCharacterBackground,
  listAlignments,
  listStarterCharacters,
} from '../stores/api'
import {
  recommendStats,
  totalPoints,
  isOverBudget,
  STAT_BUDGET,
  type AbilityScores,
} from '../utils/statRecommend'
import WizardStepper, { type WizardStepDef } from '../components/character/WizardStepper'
import WizardSummary from '../components/character/WizardSummary'
import IdentityStep from '../components/character/IdentityStep'
import CallingStep from '../components/character/CallingStep'
import AbilitiesStep from '../components/character/AbilitiesStep'
import StoryStep from '../components/character/StoryStep'
import StarterHeroGrid from '../components/character/StarterHeroGrid'
import { MAX_TRAITS, quickBuildName, type CharacterForm, type FormUpdate, type WizardErrors } from '../components/character/wizardData'
import type { BackgroundSummary, BackgroundDetail, AlignmentSummary, StarterCharacter } from '../types'

// Fallback if the backgrounds API is unreachable.
const FALLBACK_BACKGROUNDS = ['Acolyte', 'Criminal', 'Folk Hero', 'Noble', 'Sage', 'Soldier', 'Urchin', 'Outlander', 'Charlatan', 'Entertainer']

// Fallback nine alignments if the alignment API is unreachable.
const FALLBACK_ALIGNMENTS: AlignmentSummary[] = [
  { id: 'lawful_good', name: 'Lawful Good', abbreviation: 'LG', ethics: 'lawful', morals: 'good', description: 'Honors the spirit and letter of the law.' },
  { id: 'neutral_good', name: 'Neutral Good', abbreviation: 'NG', ethics: 'neutral', morals: 'good', description: 'Driven by conscience above law or chaos.' },
  { id: 'chaotic_good', name: 'Chaotic Good', abbreviation: 'CG', ethics: 'chaotic', morals: 'good', description: 'Follows their conscience with little regard for law.' },
  { id: 'lawful_neutral', name: 'Lawful Neutral', abbreviation: 'LN', ethics: 'lawful', morals: 'neutral', description: 'Acts by law, tradition, or personal code.' },
  { id: 'neutral', name: 'True Neutral', abbreviation: 'N', ethics: 'neutral', morals: 'neutral', description: 'Acts naturally, without prejudice or compulsion.' },
  { id: 'chaotic_neutral', name: 'Chaotic Neutral', abbreviation: 'CN', ethics: 'chaotic', morals: 'neutral', description: 'Follows their whims; freedom above all else.' },
  { id: 'lawful_evil', name: 'Lawful Evil', abbreviation: 'LE', ethics: 'lawful', morals: 'evil', description: 'Takes what they want within a code of order.' },
  { id: 'neutral_evil', name: 'Neutral Evil', abbreviation: 'NE', ethics: 'neutral', morals: 'evil', description: 'Pure, uncompromising selfishness.' },
  { id: 'chaotic_evil', name: 'Chaotic Evil', abbreviation: 'CE', ethics: 'chaotic', morals: 'evil', description: 'Acts with arbitrary violence and bloodlust.' },
]

const STEPS: WizardStepDef[] = [
  { id: 'identity', title: 'Identity' },
  { id: 'calling', title: 'Calling' },
  { id: 'abilities', title: 'Abilities' },
  { id: 'story', title: 'Story' },
]

const STEP_HINTS = [
  'Who walks into the story? Name them, choose their ancestry, and set their moral compass.',
  'What path do they follow? Choose a class and the background that shaped them.',
  'How capable are they? Assign six scores within the standard-array budget.',
  'What is their tale? Write the details, generate inspiration, and review your hero.',
]

const ABILITY_KEYS = ['strength', 'dexterity', 'constitution', 'intelligence', 'wisdom', 'charisma'] as const

export default function CharacterCreation() {
  const navigate = useNavigate()
  const [step, setStep] = useState(0)
  const headingRef = useRef<HTMLHeadingElement>(null)
  const prevStep = useRef(step)

  const [form, setForm] = useState<CharacterForm>({
    name: '',
    race: 'Human',
    char_class: 'Fighter',
    background: 'Soldier',
    alignment: 'lawful_good',
    strength: 15,
    dexterity: 14,
    constitution: 13,
    intelligence: 12,
    wisdom: 10,
    charisma: 8,
    backstory: '',
    // Seeded so traits are editable from the very first render.
    personality_traits: [''],
    ideal: '',
    bond: '',
    flaw: '',
  })

  const [portrait, setPortrait] = useState<string | null>(null)
  const [errors, setErrors] = useState<WizardErrors>({})
  const [quickBuildNote, setQuickBuildNote] = useState<string | null>(null)

  // Background registry + live detail preview
  const [backgrounds, setBackgrounds] = useState<string[]>(FALLBACK_BACKGROUNDS)
  const [bgDetail, setBgDetail] = useState<BackgroundDetail | null>(null)
  const [bgLoading, setBgLoading] = useState(false)

  // Alignment registry (nine alignments for the classic 3x3 grid)
  const [alignments, setAlignments] = useState<AlignmentSummary[]>(FALLBACK_ALIGNMENTS)

  const [generating, setGenerating] = useState(false)
  const [genError, setGenError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [submitError, setSubmitError] = useState<string | null>(null)

  // Pre-bundled starter heroes (optional quick-start or template for the wizard)
  const [starters, setStarters] = useState<StarterCharacter[]>([])
  const [startersOpen, setStartersOpen] = useState(true)
  const [starterBusyId, setStarterBusyId] = useState<string | null>(null)
  const [starterError, setStarterError] = useState<string | null>(null)
  const [starterNote, setStarterNote] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    listStarterCharacters()
      .then((list) => {
        if (!cancelled && Array.isArray(list)) setStarters(list)
      })
      .catch(() => { /* starters are optional; keep wizard usable */ })
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    let cancelled = false
    listBackgrounds()
      .then((list: BackgroundSummary[]) => {
        if (cancelled) return
        // Canonical (non-variant) backgrounds first for a clean picker, then variants.
        const primary = list.filter((b) => !b.variant_of).map((b) => b.name)
        const variants = list.filter((b) => b.variant_of).map((b) => b.name)
        const ordered = [...primary, ...variants]
        if (ordered.length) setBackgrounds(ordered)
      })
      .catch(() => { /* keep fallback */ })
    return () => { cancelled = true }
  }, [])

  // Fetch the nine-alignment registry once for the picker grid
  useEffect(() => {
    let cancelled = false
    listAlignments()
      .then((list: AlignmentSummary[]) => { if (!cancelled && list.length) setAlignments(list) })
      .catch(() => { /* keep fallback */ })
    return () => { cancelled = true }
  }, [])

  // Fetch detail for the selected background to show a live preview
  useEffect(() => {
    let cancelled = false
    setBgLoading(true)
    getBackground(form.background)
      .then((d: BackgroundDetail) => { if (!cancelled) setBgDetail(d) })
      .catch(() => { if (!cancelled) setBgDetail(null) })
      .finally(() => { if (!cancelled) setBgLoading(false) })
    return () => { cancelled = true }
  }, [form.background])

  // Move focus to the step heading after navigation so keyboard and screen
  // reader users land at the start of the new step.
  useEffect(() => {
    if (prevStep.current !== step) {
      headingRef.current?.focus()
      prevStep.current = step
    }
  }, [step])

  const clearError = (key: keyof WizardErrors) => {
    setErrors((prev) => {
      if (!prev[key]) return prev
      const next = { ...prev }
      delete next[key]
      return next
    })
  }

  const update: FormUpdate = (key, value) => {
    setForm((prev) => ({ ...prev, [key]: value }))
    if (key === 'name') clearError('name')
    if ((ABILITY_KEYS as readonly string[]).includes(key)) clearError('abilities')
  }

  // --- Ability-score budget ---
  const currentScores: AbilityScores = {
    strength: form.strength,
    dexterity: form.dexterity,
    constitution: form.constitution,
    intelligence: form.intelligence,
    wisdom: form.wisdom,
    charisma: form.charisma,
  }
  const spent = totalPoints(currentScores)
  const overBudget = isOverBudget(currentScores)

  const applyRecommendedStats = () => {
    setForm((prev) => ({ ...prev, ...recommendStats(prev.char_class) }))
    clearError('abilities')
  }

  // --- Navigation & validation ---

  const goTo = (index: number) => {
    setErrors({})
    setStep(index)
  }

  const goBack = () => {
    setErrors({})
    setStep((s) => Math.max(s - 1, 0))
  }

  const validateStep = (index: number): boolean => {
    if (index === 0 && !form.name.trim()) {
      setErrors({ name: 'Give your hero a name before continuing.' })
      return false
    }
    if (index === 2 && overBudget) {
      setErrors({
        abilities: `Your scores total ${spent} points; the standard-array budget is ${STAT_BUDGET}. Lower a few scores to continue.`,
      })
      return false
    }
    return true
  }

  const goNext = () => {
    if (!validateStep(step)) return
    setErrors({})
    setStep((s) => Math.min(s + 1, STEPS.length - 1))
  }

  const goCreate = () => {
    if (!form.name.trim()) {
      setStep(0)
      setErrors({ name: 'Give your hero a name before creating them.' })
      return
    }
    if (overBudget) {
      setStep(2)
      setErrors({
        abilities: `Your scores total ${spent} points; the standard-array budget is ${STAT_BUDGET}. Lower a few scores to create your hero.`,
      })
      return
    }
    void handleSubmit()
  }

  // --- Actions ---

  const handleQuickBuild = () => {
    const rec = recommendStats(form.char_class)
    const needsName = !form.name.trim()
    setForm((prev) => ({
      ...prev,
      ...rec,
      name: prev.name.trim() ? prev.name : quickBuildName(prev.char_class),
    }))
    clearError('abilities')
    clearError('name')
    setQuickBuildNote(
      `Ready-to-play ${form.char_class}: recommended spread applied${needsName ? ', with a placeholder name you can change' : ''}.`,
    )
  }

  const handleGenerateFlavor = async () => {
    setGenerating(true)
    setGenError(null)
    // Recommend class-appropriate ability scores alongside the flavour text,
    // and send exactly those scores so the payload matches what is displayed.
    const rec = recommendStats(form.char_class)
    setForm((prev) => ({ ...prev, ...rec }))
    try {
      const flavor = await generateCharacterFlavor({
        race: form.race,
        char_class: form.char_class,
        background: form.background,
        alignment: form.alignment,
        strength: rec.strength,
        dexterity: rec.dexterity,
        constitution: rec.constitution,
        intelligence: rec.intelligence,
        wisdom: rec.wisdom,
        charisma: rec.charisma,
      })
      setForm((prev) => ({
        ...prev,
        name: flavor.name,
        backstory: flavor.backstory,
        personality_traits: flavor.personality_traits.length
          ? flavor.personality_traits.slice(0, MAX_TRAITS)
          : [''],
        ideal: flavor.ideal,
        bond: flavor.bond,
        flaw: flavor.flaw,
      }))
      clearError('name')
    } catch {
      setGenError('Could not generate character details. You can write your own backstory below.')
    } finally {
      setGenerating(false)
    }
  }

  const handleQuickStartStarter = async (starter: StarterCharacter) => {
    if (starterBusyId || loading) return
    setStarterBusyId(starter.id)
    setStarterError(null)
    try {
      const character = await createStarterCharacter(starter.id)
      navigate('/world/new', { state: { characterId: character.id } })
    } catch {
      setStarterError(`Could not prepare ${starter.name}. Is the backend running?`)
      setStarterBusyId(null)
    }
  }

  const handleCustomizeStarter = (starter: StarterCharacter) => {
    setForm({
      name: starter.name,
      race: starter.race,
      char_class: starter.char_class,
      background: starter.background,
      alignment: starter.alignment,
      strength: starter.strength,
      dexterity: starter.dexterity,
      constitution: starter.constitution,
      intelligence: starter.intelligence,
      wisdom: starter.wisdom,
      charisma: starter.charisma,
      backstory: starter.backstory,
      personality_traits: starter.personality_traits.length
        ? [...starter.personality_traits]
        : [''],
      ideal: starter.ideal,
      bond: starter.bond,
      flaw: starter.flaw,
    })
    setPortrait(starter.portrait_id)
    setErrors({})
    setQuickBuildNote(null)
    setStarterError(null)
    setStarterNote(`Loaded ${starter.name} into the wizard — tweak anything below or create them right away.`)
    setStep(0)
    headingRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'center' })
  }

  const handleSubmit = async () => {
    setLoading(true)
    setSubmitError(null)
    try {
      // Create the character without a background, then apply the background
      // via its dedicated endpoint so the starting equipment + gold pouch are
      // granted (the create endpoint only stores the background string).
      const { background: _background, ...createPayload } = form
      void _background
      const character = await createCharacter({
        ...createPayload,
        personality_traits: form.personality_traits.map((t) => t.trim()).filter(Boolean),
      })
      try {
        await setCharacterBackground(character.id, form.background, true)
      } catch {
        // Equipment grant is best-effort; the character is still valid.
      }
      navigate('/world/new', { state: { characterId: character.id } })
    } catch {
      setSubmitError('Failed to create character. Is the backend running?')
      setLoading(false)
    }
  }

  return (
    <div className="max-w-5xl mx-auto p-4 sm:p-8 view-enter">
      <header className="mb-5 sm:mb-6 border-b border-outline-variant pb-4 animate-slide-up">
        <div className="flex items-center justify-between gap-2 mb-2">
          <button
            type="button"
            onClick={() => navigate('/')}
            className="text-xs font-bold text-on-surface-variant hover:text-primary transition-colors"
          >
            ← Back to Campaigns
          </button>
          <ThemeToggle />
        </div>
        <h1 className="font-headline text-3xl sm:text-4xl font-bold text-on-surface">Create Your Hero</h1>
        <p className="text-on-surface-variant text-sm mt-1">
          A four-chapter prologue before your first adventure.
        </p>
      </header>

      {starters.length > 0 && (
        <section
          aria-labelledby="starter-heroes-heading"
          className="panel mb-6 p-4 sm:p-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="font-mono text-[10px] font-semibold uppercase tracking-[0.2em] text-primary">
                Quick Start
              </p>
              <h2
                id="starter-heroes-heading"
                className="font-headline text-2xl font-bold text-on-surface"
              >
                Ready-Made Heroes
              </h2>
              <p className="mt-0.5 text-xs text-on-surface-variant">
                Jump straight in with a fully equipped level 1 hero, or load one into the wizard below.
              </p>
            </div>
            <button
              type="button"
              aria-expanded={startersOpen}
              onClick={() => setStartersOpen((open) => !open)}
              className="btn-secondary px-3 py-1 text-xs"
            >
              {startersOpen ? 'Hide' : 'Show'}
            </button>
          </div>

          {starterError && (
            <p role="alert" className="mt-3 text-sm text-blood-400">
              {starterError}
            </p>
          )}

          {startersOpen && (
            <div className="mt-4">
              <StarterHeroGrid
                starters={starters}
                busyId={starterBusyId}
                disabled={loading}
                primaryLabel="Play"
                onQuickStart={handleQuickStartStarter}
                onCustomize={handleCustomizeStarter}
              />
            </div>
          )}
        </section>
      )}

      {starterNote && (
        <p role="status" className="mb-4 rounded border border-primary/40 bg-surface-container-low px-3.5 py-2 text-xs text-on-surface">
          {starterNote}
        </p>
      )}

      <div className="flex flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_17rem] lg:gap-6 lg:items-start">
        <div className="order-2 lg:order-1 min-w-0">
          <WizardStepper steps={STEPS} current={step} onGo={goTo} />

          <div className="panel p-4 sm:p-6">
            <div className="mb-4 sm:mb-5">
              <p className="text-[11px] uppercase tracking-[0.2em] text-gold-500">
                Chapter {step + 1} of {STEPS.length}
              </p>
              <h2
                ref={headingRef}
                tabIndex={-1}
                className="font-fantasy text-xl sm:text-2xl text-parchment-200 mt-0.5"
              >
                {STEPS[step].title}
              </h2>
              <p className="text-parchment-500 text-xs sm:text-sm leading-relaxed">
                {STEP_HINTS[step]}
              </p>
            </div>

            {step === 0 && (
              <IdentityStep
                form={form}
                update={update}
                portrait={portrait}
                onPortrait={setPortrait}
                alignments={alignments}
                errors={errors}
              />
            )}
            {step === 1 && (
              <CallingStep
                form={form}
                update={update}
                backgrounds={backgrounds}
                bgDetail={bgDetail}
                bgLoading={bgLoading}
                onQuickBuild={handleQuickBuild}
                quickBuildNote={quickBuildNote}
              />
            )}
            {step === 2 && (
              <AbilitiesStep
                form={form}
                update={update}
                onRecommend={applyRecommendedStats}
                spent={spent}
                overBudget={overBudget}
                errors={errors}
              />
            )}
            {step === 3 && (
              <StoryStep
                form={form}
                update={update}
                portrait={portrait}
                alignments={alignments}
                generating={generating}
                genError={genError}
                onGenerate={handleGenerateFlavor}
                onEditStep={goTo}
              />
            )}
          </div>

          {/* Step navigation */}
          <div className="mt-4 flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={goBack}
              disabled={step === 0 || loading}
              className="btn-secondary"
            >
              ← Back
            </button>
            {step < STEPS.length - 1 ? (
              <button type="button" onClick={goNext} className="btn-primary">
                Next →
              </button>
            ) : (
              <button type="button" onClick={goCreate} disabled={loading} className="btn-primary">
                {loading ? 'Creating…' : <>Create Hero <InlineIcon name="sword" /></>}
              </button>
            )}
          </div>
          {submitError && (
            <p role="alert" className="text-blood-400 text-sm mt-3 text-center">{submitError}</p>
          )}
        </div>

        <div className="order-1 lg:order-2 lg:sticky lg:top-6">
          <WizardSummary
            form={form}
            portrait={portrait}
            alignments={alignments}
            spent={spent}
            overBudget={overBudget}
          />
        </div>
      </div>
    </div>
  )
}
