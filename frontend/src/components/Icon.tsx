import type { ReactNode, SVGProps } from 'react'

/**
 * AutoDM icon set.
 *
 * One consistent family: 24×24 grid, 1.6px round-cap strokes, currentColor,
 * outline-first with filled details only for pupils and keyholes. Icons are
 * decorative by default (aria-hidden); pass `title` when an icon stands alone
 * and needs an accessible name.
 */
export type IconName =
  | 'd20'
  | 'sword'
  | 'shield'
  | 'heart'
  | 'sparkles'
  | 'scroll'
  | 'book'
  | 'map'
  | 'compass'
  | 'coin'
  | 'flame'
  | 'skull'
  | 'bow'
  | 'potion'
  | 'helmet'
  | 'backpack'
  | 'campfire'
  | 'tent'
  | 'moon'
  | 'sun'
  | 'eye'
  | 'lock'
  | 'key'
  | 'user'
  | 'users'
  | 'chat'
  | 'send'
  | 'chevron-down'
  | 'chevron-up'
  | 'chevron-left'
  | 'chevron-right'
  | 'close'
  | 'plus'
  | 'minus'
  | 'check'
  | 'alert'
  | 'info'
  | 'clock'
  | 'star'
  | 'drop'
  | 'leaf'
  | 'wand'
  | 'hammer'
  | 'target'
  | 'arrow-left'
  | 'arrow-right'
  | 'quill'
  | 'grid'
  | 'move'
  | 'layers'

const ICON_GLYPHS: Record<IconName, ReactNode> = {
  d20: (
    <>
      <path d="M12 2.5 20 7v10l-8 4.5L4 17V7z" />
      <path d="m12 8 5 8H7z" />
      <path d="M12 2.5V8M20 17l-3-1M4 17l3-1" />
    </>
  ),
  sword: (
    <>
      <path d="M12 2.5 14.5 5v8.5h-5V5z" />
      <path d="M6.5 13.5h11" />
      <path d="M12 13.5v6" />
      <path d="M9.5 21h5" />
    </>
  ),
  shield: (
    <>
      <path d="M12 2.5 20 6v5.5c0 4.8-3.3 8.2-8 10-4.7-1.8-8-5.2-8-10V6z" />
      <path d="m8.5 11.5 3.5 3.5 3.5-3.5" />
    </>
  ),
  heart: (
    <path d="M12 20.5C7.5 17.7 4 14.6 4 10.9 4 8 6.1 5.8 8.8 5.8c1.5 0 2.5.7 3.2 1.7.7-1 1.7-1.7 3.2-1.7C17.9 5.8 20 8 20 10.9c0 3.7-3.5 6.8-8 9.6Z" />
  ),
  sparkles: (
    <>
      <path d="M11 3.5 12.7 8.3 17.5 10l-4.8 1.7L11 16.5l-1.7-4.8L4.5 10l4.8-1.7z" />
      <path d="m18 15.5.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z" />
    </>
  ),
  scroll: (
    <>
      <path d="M6 3.5h12v13.5c0 1.8-1.4 3.5-3.2 3.5H6z" />
      <path d="M9 8h6M9 11.5h6M9 15h3.5" />
    </>
  ),
  book: (
    <>
      <path d="M12 6.5C10.4 5 8.4 4.5 4.5 4.5v14c3.9 0 5.9.5 7.5 2 1.6-1.5 3.6-2 7.5-2v-14c-3.9 0-5.9.5-7.5 2Z" />
      <path d="M12 6.5v14" />
      <path d="M7.5 9h2M7.5 12h2M14.5 9h2M14.5 12h2" />
    </>
  ),
  map: (
    <>
      <path d="M9 4.5 3.5 6.5v13L9 17.5l6 2 5.5-2v-13l-5.5 2z" />
      <path d="M9 4.5v13M15 6.5v13" />
      <path d="m6.5 11.5 2 2M8.5 11.5l-2 2" />
    </>
  ),
  compass: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="m15.5 8.5-2 5-5 2 2-5z" />
    </>
  ),
  coin: (
    <>
      <circle cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="5.5" />
      <path d="m12 8.5 3 3.5-3 3.5L9 12z" />
    </>
  ),
  flame: (
    <>
      <path d="M12 21c-3.9 0-6.5-2.6-6.5-6 0-2.6 1.5-4.7 2.8-6.6.9-1.4 1.5-2.7 1.2-4.9 3.1 1 4.8 3.2 5.2 5.6.6-.9.9-1.9.8-3.1 2.2 1.9 3.5 4.6 3.5 7.4 0 4.2-3 7.6-7 7.6Z" />
      <path d="M12 20.5c-1.6 0-2.8-1.2-2.8-2.8 0-1.5 1-2.6 1.8-3.9.4-.7.7-1.4.6-2.3 1.5.7 2.2 2 2.4 3.2.3-.3.5-.6.6-1 .6.9.9 2 .9 3.1 0 2.1-1.4 3.7-3.5 3.7Z" />
    </>
  ),
  skull: (
    <>
      <path d="M12 3a6.8 6.8 0 0 0-4 12.3V19a2 2 0 0 0 2 2h4a2 2 0 0 0 2-2v-3.7A6.8 6.8 0 0 0 12 3Z" />
      <circle cx="9.3" cy="9.6" r="1.4" fill="currentColor" stroke="none" />
      <circle cx="14.7" cy="9.6" r="1.4" fill="currentColor" stroke="none" />
      <path d="m12 12-1 1.8h2z" />
      <path d="M10 17.5v3M14 17.5v3" />
    </>
  ),
  bow: (
    <>
      <path d="M6 3.5c9 3.5 9 13.5 0 17" />
      <path d="m6 3.5 7 8.5L6 20.5" />
      <path d="M8.5 12H21" />
      <path d="m17.5 8.5 3.5 3.5-3.5 3.5" />
      <path d="m8.5 12-2-2M8.5 12l-2 2" />
    </>
  ),
  potion: (
    <>
      <path d="M9.5 3.5h5" />
      <path d="M10.5 3.5v5L6 17.2A2.5 2.5 0 0 0 8.3 21h7.4a2.5 2.5 0 0 0 2.3-3.8L13.5 8.5v-5" />
      <path d="M8 14.5h8" />
      <circle cx="10.5" cy="17.5" r=".8" fill="currentColor" stroke="none" />
      <circle cx="13.5" cy="18.5" r=".8" fill="currentColor" stroke="none" />
    </>
  ),
  helmet: (
    <>
      <path d="M4.5 13a7.5 7.5 0 0 1 15 0v5a2.5 2.5 0 0 1-2.5 2.5h-10A2.5 2.5 0 0 1 4.5 18z" />
      <path d="M4.5 13h15M8 20.5v-4M16 20.5v-4M12 5.5V13" />
    </>
  ),
  backpack: (
    <>
      <rect x="5" y="7.5" width="14" height="13" rx="2.5" />
      <path d="M8.5 7.5V6a3.5 3.5 0 0 1 7 0v1.5" />
      <path d="M5 13h14" />
      <path d="M9.5 13v3.5h5V13" />
    </>
  ),
  campfire: (
    <>
      <path d="m3.5 19.5 17-3M3.5 16.5l17 3" />
      <path d="M12 15.5c-2.4 0-4-1.7-4-4 0-2 1.4-3.4 2.4-5 .5-.8.8-1.6.6-2.5 2 1 3 2.3 3.3 4 .5-.5.7-1.1.7-1.8 1.4 1.2 2 2.9 2 5 0 2.5-1.6 4.3-5 4.3Z" />
    </>
  ),
  tent: (
    <>
      <path d="M12 4 3.5 20h17z" />
      <path d="M12 4v16" />
      <path d="m8.5 20 3.5-8 3.5 8" />
    </>
  ),
  moon: (
    <>
      <path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5Z" />
      <path d="m16.5 4.5.6 1.4 1.4.6-1.4.6-.6 1.4-.6-1.4-1.4-.6 1.4-.6z" />
    </>
  ),
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M18.7 5.3l-1.4 1.4M6.7 17.3l-1.4 1.4" />
    </>
  ),
  eye: (
    <>
      <path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z" />
      <circle cx="12" cy="12" r="3.2" />
      <circle cx="12" cy="12" r="1.2" fill="currentColor" stroke="none" />
    </>
  ),
  lock: (
    <>
      <rect x="4.5" y="10.5" width="15" height="10" rx="2.5" />
      <path d="M8 10.5V7a4 4 0 0 1 8 0v3.5" />
      <path d="M12 14v3" />
    </>
  ),
  key: (
    <>
      <circle cx="8" cy="8" r="4.5" />
      <path d="m11.2 11.2 8.3 8.3" />
      <path d="m16 16 2.2-2.2M18.5 18.5l2-2" />
    </>
  ),
  user: (
    <>
      <circle cx="12" cy="8" r="4" />
      <path d="M4.5 20.5c.8-4 3.7-6.5 7.5-6.5s6.7 2.5 7.5 6.5" />
    </>
  ),
  users: (
    <>
      <circle cx="9" cy="8.5" r="3.5" />
      <path d="M2.5 20c.7-3.6 3.3-5.8 6.5-5.8s5.8 2.2 6.5 5.8" />
      <path d="M15.5 5.4a3.5 3.5 0 0 1 0 6.2" />
      <path d="M18 14.5c2 .7 3.2 2.6 3.5 5.5" />
    </>
  ),
  chat: (
    <>
      <path d="M4 4.5h16A1.5 1.5 0 0 1 21.5 6v10a1.5 1.5 0 0 1-1.5 1.5h-8.5l-5 3.5v-3.5H4A1.5 1.5 0 0 1 2.5 16V6A1.5 1.5 0 0 1 4 4.5Z" />
      <path d="M7 9.5h10M7 12.5h6" />
    </>
  ),
  send: (
    <>
      <path d="m3 11 18-7-7 18-2.5-8.5z" />
      <path d="M21 4 11.5 12.5" />
    </>
  ),
  'chevron-down': <path d="m6 9.5 6 6 6-6" />,
  'chevron-up': <path d="m6 14.5 6-6 6 6" />,
  'chevron-left': <path d="m14.5 6-6 6 6 6" />,
  'chevron-right': <path d="m9.5 6 6 6-6 6" />,
  close: <path d="M6 6l12 12M18 6 6 18" />,
  plus: <path d="M12 5v14M5 12h14" />,
  minus: <path d="M5 12h14" />,
  check: <path d="m4.5 12.5 5 5 10-11" />,
  alert: (
    <>
      <path d="M10.3 4.5 2.5 18a2 2 0 0 0 1.7 3h15.6a2 2 0 0 0 1.7-3L13.7 4.5a2 2 0 0 0-3.4 0Z" />
      <path d="M12 9v5" />
      <circle cx="12" cy="17.5" r=".9" fill="currentColor" stroke="none" />
    </>
  ),
  info: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5.5" />
      <circle cx="12" cy="7.5" r=".9" fill="currentColor" stroke="none" />
    </>
  ),
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3.5 2" />
    </>
  ),
  star: <path d="m12 3 2.7 5.7 6.3.8-4.6 4.3 1.2 6.2-5.6-3-5.6 3 1.2-6.2L3 9.5l6.3-.8z" />,
  drop: (
    <>
      <path d="M12 2.5S5 10 5 14.5a7 7 0 0 0 14 0C19 10 12 2.5 12 2.5Z" />
      <path d="M9 15a3 3 0 0 0 3 3" />
    </>
  ),
  leaf: (
    <>
      <path d="M20 4C10 4 4 9 4 16c0 2.5 1.5 4 4 4 7 0 12-6 12-16Z" />
      <path d="M4.5 19.5C8 14 12 10.5 17 7.5" />
    </>
  ),
  wand: (
    <>
      <path d="M4 20 14.5 9.5" />
      <path d="m17 2.5.9 2.3 2.3.9-2.3.9-.9 2.3-.9-2.3-2.3-.9 2.3-.9z" />
      <path d="m19.5 13.5.5 1.2 1.2.5-1.2.5-.5 1.2-.5-1.2-1.2-.5 1.2-.5z" />
    </>
  ),
  hammer: (
    <>
      <path d="m12 3.5 8.5 8.5-3.5 3.5-8.5-8.5z" />
      <path d="m11 11-7.5 8.5" />
      <path d="m17.5 6.5-3 3" />
    </>
  ),
  target: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="5" />
      <circle cx="12" cy="12" r="1.5" fill="currentColor" stroke="none" />
      <path d="M12 1.5v2M12 20.5v2M1.5 12h2M20.5 12h2" />
    </>
  ),
  'arrow-left': <path d="M20 12H4M10 6l-6 6 6 6" />,
  'arrow-right': <path d="M4 12h16M14 6l6 6-6 6" />,
  quill: (
    <>
      <path d="M20.5 3.5c-7 .5-11.5 3.5-13 8-.8 2.3-1 4.5-3 7 2.5-2 4.7-2.2 7-3 4.5-1.5 7.5-6 9-12Z" />
      <path d="M20.5 3.5 6 16.5" />
      <path d="M9 9.5c1.5.5 3 1 4.5 1" />
    </>
  ),
  grid: (
    <>
      <rect x="3.5" y="3.5" width="17" height="17" rx="1.5" />
      <path d="M3.5 9.2h17M3.5 14.8h17M9.2 3.5v17M14.8 3.5v17" />
    </>
  ),
  move: (
    <>
      <path d="M12 3v18M3 12h18" />
      <path d="m9 6 3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3" />
    </>
  ),
  layers: (
    <>
      <path d="m12 3.5 8.5 4.5L12 12.5 3.5 8 12 3.5Z" />
      <path d="m3.5 12.5 8.5 4.5 8.5-4.5" />
      <path d="m3.5 16.5 8.5 4.5 8.5-4.5" />
    </>
  ),
}

export const ICON_NAMES = Object.keys(ICON_GLYPHS) as IconName[]

export interface IconProps extends Omit<SVGProps<SVGSVGElement>, 'children'> {
  /** Which glyph to render. */
  name: IconName
  /** Rendered width and height in px (or any CSS length). Defaults to 20. */
  size?: number | string
  /**
   * Accessible label. When provided the icon becomes role="img" with a
   * <title>; when omitted it is treated as decorative and hidden from
   * assistive technology.
   */
  title?: string
  /** Stroke weight on the 24-unit grid. Defaults to 1.6. */
  strokeWidth?: number
}

export function Icon({
  name,
  size = 20,
  title,
  strokeWidth = 1.6,
  className,
  ...rest
}: IconProps) {
  const labelled = Boolean(title)

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 24 24"
      width={size}
      height={size}
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      role={labelled ? 'img' : undefined}
      aria-hidden={labelled ? undefined : true}
      focusable="false"
      data-icon={name}
      {...rest}
    >
      {labelled ? <title>{title}</title> : null}
      {ICON_GLYPHS[name]}
    </svg>
  )
}

export default Icon

/** Decorative glyph aligned with adjacent control text. */
export function InlineIcon({ name }: { name: IconName }) {
  return <Icon name={name} size={16} className="inline-block align-text-bottom" />
}
