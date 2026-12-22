/**
 * Decorative portrait illustrations for the character-creation wizard.
 *
 * These are hand-drawn inline SVGs — local assets only, no network or
 * backend calls. Every glyph is purely decorative: the containing picker
 * buttons carry the accessible text labels, and the SVGs themselves are
 * `aria-hidden` and `focusable="false"` so assistive tech skips them.
 */

export interface PortraitOption {
  id: string
  /** Visible + accessible name of the style. */
  label: string
}

export const PORTRAIT_OPTIONS: PortraitOption[] = [
  { id: 'wanderer', label: 'Hooded Wanderer' },
  { id: 'knight', label: 'Knight' },
  { id: 'mage', label: 'Mage' },
  { id: 'archer', label: 'Archer' },
  { id: 'shadow', label: 'Shadow' },
  { id: 'devout', label: 'Devout' },
]

/** The decorative label for a portrait id ("No portrait" for unknown/null). */
export const portraitLabel = (id: string | null): string =>
  PORTRAIT_OPTIONS.find((p) => p.id === id)?.label ?? 'No portrait'

// Restrained ink-and-gold palette (matches the Tailwind theme).
const INK = '#4a3d28' // parchment-800 silhouette
const LINE = '#d4c19a' // parchment-300 linework
const GOLD = '#d4af37' // gold accent
const BLOOD = '#7a1515' // crimson accent

function glyphFor(id: string) {
  switch (id) {
    case 'knight':
      return (
        <>
          {/* crested helm */}
          <path d="M24 18a8 8 0 0 1 16 0v14a8 8 0 0 1-16 0V18z" fill={INK} />
          <path d="M32 10c-5 0-8 3-8 7 3-2 13-2 16 0 0-4-3-7-8-7z" fill={BLOOD} />
          <rect x="27" y="24" width="10" height="2" rx="1" fill={GOLD} />
          <rect x="30" y="29" width="4" height="3" rx="1" fill={LINE} opacity="0.55" />
          <path d="M20 46c0-6 5-9 12-9s12 3 12 9v8H20v-8z" fill={INK} />
        </>
      )
    case 'mage':
      return (
        <>
          {/* pointed hat + brim */}
          <path d="M32 8l10 18H22L32 8z" fill={INK} />
          <path d="M14 28h36v4H14v-4z" fill={INK} />
          <path d="M44 12l1.2 2.8L48 16l-2.8 1.2L44 20l-1.2-2.8L40 16l2.8-1.2L44 12z" fill={GOLD} />
          {/* beard + shoulders */}
          <path d="M26 32h12l-6 12-6-12z" fill={LINE} opacity="0.5" />
          <path d="M18 56c0-9 6-12 14-12s14 3 14 12v2H18v-2z" fill={INK} />
        </>
      )
    case 'archer':
      return (
        <>
          {/* drawn bow */}
          <path d="M42 12c10 10 10 30 0 40" stroke={LINE} strokeWidth="3" fill="none" strokeLinecap="round" />
          <path d="M42 12v40" stroke={INK} strokeWidth="1.5" />
          <path d="M16 32h30" stroke={GOLD} strokeWidth="2.5" strokeLinecap="round" />
          <path d="M46 32l-6-3v6l6-3z" fill={GOLD} />
          {/* hooded head */}
          <path d="M20 18a8 8 0 0 1 16 0v6H20v-6z" fill={INK} />
          <path d="M14 50c1-8 5-10 14-10s13 2 14 10v6H14v-6z" fill={INK} />
        </>
      )
    case 'shadow':
      return (
        <>
          {/* half-mask */}
          <path d="M22 20a10 10 0 0 1 20 0v8a10 10 0 0 1-20 0v-8z" fill={INK} />
          <rect x="26" y="22" width="5" height="2" rx="1" fill={GOLD} />
          <rect x="34" y="22" width="4" height="2" rx="1" fill={GOLD} opacity="0.6" />
          {/* dagger */}
          <path d="M31 36h2l1 14h-4l1-14z" fill={LINE} />
          <path d="M28 50h8v3h-8v-3z" fill={GOLD} />
          <path d="M20 56c0-5 4-7 12-7s12 2 12 7v2H20v-2z" fill={INK} />
        </>
      )
    case 'devout':
      return (
        <>
          {/* halo + bowed head */}
          <circle cx="32" cy="18" r="10" stroke={GOLD} strokeWidth="1.5" fill="none" opacity="0.8" />
          <circle cx="32" cy="24" r="7" fill={INK} />
          <path d="M18 52c0-8 6-11 14-11s14 3 14 11v6H18v-6z" fill={INK} />
          {/* holy sigil */}
          <path d="M32 40l1.6 3.4 3.4 1.6-3.4 1.6L32 50l-1.6-3.4L27 45l3.4-1.6L32 40z" fill={GOLD} />
        </>
      )
    case 'wanderer':
    default:
      return (
        <>
          {/* deep hood, face lost in shadow */}
          <path d="M32 10c-9 0-14 8-14 17v5h28v-5c0-9-5-17-14-17z" fill={INK} />
          <path d="M28 24h8l-4 8-4-8z" fill={BLOOD} opacity="0.55" />
          {/* travel cloak + gold clasp */}
          <path d="M14 58c1-13 8-17 18-17s17 4 18 17H14z" fill={INK} />
          <circle cx="32" cy="44" r="2.5" fill={GOLD} />
        </>
      )
  }
}

/**
 * Render one decorative portrait glyph.
 * Always aria-hidden / focusable="false" — never a11y content.
 */
export default function PortraitGlyph({ id, className = '' }: { id: string | null; className?: string }) {
  return (
    <svg viewBox="0 0 64 64" className={className} aria-hidden="true" focusable="false">
      {glyphFor(id ?? 'wanderer')}
    </svg>
  )
}
