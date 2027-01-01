import { useMemo, useState } from 'react'
import Icon, { InlineIcon } from './Icon'
import type { Attack, BattleMapTile, Encounter } from '../types'
import { visibleAttacks } from '../utils/attacks'
import {
  attackRangeFt,
  computeReachableTiles,
  distanceFeet,
  getAvailableMovement,
  getEffectiveSpeed,
  hasHalfCover,
  isGlobalDifficult,
  resolveBattleMapView,
  tileKey,
  type ReachableEntry,
} from '../utils/battlemap'

interface BattleMapProps {
  encounter: Encounter
  currentTurnId: string | null
  roundNumber: number
  isPlayerTurn: boolean
  busy?: boolean
  maxAttacks?: number
  selectedEnemyId?: string | null
  onSelectEnemy?: (enemyId: string) => void
  onMove: (toX: number, toY: number) => void
  onAttack: (attackerId: string, targetId: string, attack: Attack, enforceRange: boolean) => void
  onOpenActions: () => void
  onOpenSpells?: () => void
  onNextTurn: () => void
  onResolveEnemyTurn: () => void
}

const THEME_BG: Record<string, string> = {
  bridge: 'bg-[#DCE6EA] dark:bg-[#192326]',
  forest: 'bg-[#DFE8DE] dark:bg-[#18221A]',
  cavern: 'bg-[#DFDCDA] dark:bg-[#1D1B1A]',
  tavern: 'bg-[#EAE1D5] dark:bg-[#231D17]',
  ruins: 'bg-[#E2E4E1] dark:bg-[#1D201F]',
  ice: 'bg-[#E1ECEF] dark:bg-[#172226]',
  plains: 'bg-[#E5E8DC] dark:bg-[#1C2119]',
  dungeon: 'bg-[#DDE1E2] dark:bg-[#191C1D]',
}

function tileSurfaceClass(tile: BattleMapTile): string {
  switch (tile) {
    case 'difficult':
      return 'bg-warning/15 dark:bg-warning/15'
    case 'cover':
      return 'bg-tertiary/20 dark:bg-tertiary/25'
    case 'obstacle':
      return 'bg-on-surface/20 dark:bg-on-surface/20'
    default:
      return ''
  }
}

function initials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? '')
    .join('')
}

function compactTokenLabel(name: string, hp: number): string {
  const numbered = name.match(/^(\S+)(?:.*\s(\d+))$/)
  if (numbered) {
    return `${numbered[1][0].toUpperCase()}${numbered[2]} · ${hp}`
  }
  return `${name.split(/\s+/)[0].slice(0, 6)} · ${hp}`
}

function hpBarTone(current: number, max: number): string {
  const pct = max > 0 ? (current / max) * 100 : 0
  if (pct > 50) return 'bg-success'
  if (pct > 25) return 'bg-warning'
  return 'bg-secondary'
}

export default function BattleMap({
  encounter,
  currentTurnId,
  roundNumber,
  isPlayerTurn,
  busy = false,
  maxAttacks = 1,
  selectedEnemyId: controlledEnemyId,
  onSelectEnemy,
  onMove,
  onAttack,
  onOpenActions,
  onOpenSpells,
  onNextTurn,
  onResolveEnemyTurn,
}: BattleMapProps) {
  const [showGrid, setShowGrid] = useState(true)
  const [collapsed, setCollapsed] = useState(false)
  const [hoveredKey, setHoveredKey] = useState<string | null>(null)
  const [internalEnemyId, setInternalEnemyId] = useState<string | null>(null)
  const selectedEnemyId = controlledEnemyId !== undefined ? controlledEnemyId : internalEnemyId
  const setSelectedEnemyId = (id: string) => {
    setInternalEnemyId(id)
    onSelectEnemy?.(id)
  }

  const { map, tokens, hasServerPositions } = useMemo(
    () => resolveBattleMapView(encounter.battlemap, encounter.combatants),
    [encounter.battlemap, encounter.combatants],
  )

  const player = useMemo(
    () => tokens.find((c) => c.side === 'player') ?? null,
    [tokens],
  )
  const livingEnemies = useMemo(
    () => tokens.filter((c) => c.side === 'enemy' && c.current_hp > 0),
    [tokens],
  )
  const currentTurnCombatant = useMemo(
    () => tokens.find((c) => c.id === currentTurnId) ?? null,
    [tokens, currentTurnId],
  )

  const initiativeOrder = useMemo(
    () => [...tokens].sort((a, b) => b.initiative - a.initiative),
    [tokens],
  )

  // Default target selection: nearest living enemy so attacking takes one click.
  const selectedEnemy = useMemo(() => {
    const explicit = livingEnemies.find((e) => e.id === selectedEnemyId)
    if (explicit) return explicit
    if (!livingEnemies.length) return null
    if (!player || player.x == null || player.y == null) return livingEnemies[0]
    return [...livingEnemies].sort((a, b) => {
      const da = a.x != null && a.y != null ? distanceFeet(player.x!, player.y!, a.x, a.y) : 999
      const db = b.x != null && b.y != null ? distanceFeet(player.x!, player.y!, b.x, b.y) : 999
      return da - db
    })[0]
  }, [livingEnemies, selectedEnemyId, player])

  const globalDifficult = useMemo(
    () => isGlobalDifficult(encounter.environment),
    [encounter.environment],
  )

  const reachable = useMemo<Map<string, ReachableEntry>>(() => {
    if (!isPlayerTurn || !player || !hasServerPositions || busy) {
      return new Map<string, ReachableEntry>()
    }
    return computeReachableTiles(map, player, tokens, globalDifficult)
  }, [isPlayerTurn, player, hasServerPositions, busy, map, tokens, globalDifficult])

  const hoveredEntry = hoveredKey ? reachable.get(hoveredKey) ?? null : null
  const availMove = player ? getAvailableMovement(player) : 0
  const maxMove = player ? getEffectiveSpeed(player) + (player.bonus_movement ?? 0) : 30

  const targetDist =
    player && selectedEnemy && player.x != null && player.y != null && selectedEnemy.x != null && selectedEnemy.y != null
      ? distanceFeet(player.x, player.y, selectedEnemy.x, selectedEnemy.y)
      : null

  const targetInCover =
    selectedEnemy && selectedEnemy.x != null && selectedEnemy.y != null
      ? hasHalfCover(map, selectedEnemy.x, selectedEnemy.y)
      : false

  const themeBg = THEME_BG[map.theme] ?? THEME_BG.dungeon

  return (
    <section
      aria-label="Tactical Battlemap"
      className="rounded border border-outline-variant bg-surface-lowest overflow-hidden"
    >
      {/* Map Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 sm:px-4 py-2 border-b border-outline-variant bg-surface-low">
        <div className="flex items-center gap-2 min-w-0">
          <Icon name="compass" size={16} className="shrink-0 text-primary" />
          <h2 className="font-title text-sm font-bold text-on-surface truncate">
            Tactical Battlemap — {map.label}
          </h2>
          <span className="hidden sm:inline font-mono text-[11px] font-medium text-on-surface-variant tabular-nums border border-outline-variant rounded px-1.5 py-0.5 bg-surface-lowest">
            5ft Grid
          </span>
        </div>

        <div className="flex items-center gap-2">
          {player && (
            <span
              className="font-mono text-xs font-semibold tabular-nums text-primary bg-surface-variant border border-outline-variant rounded px-2 py-0.5"
              title="Remaining movement this turn"
            >
              Move {availMove}/{maxMove} ft
            </span>
          )}
          <button
            type="button"
            aria-pressed={showGrid}
            onClick={() => setShowGrid((v) => !v)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold transition-colors duration-state-change ease-state-change ${
              showGrid
                ? 'bg-primary text-on-primary'
                : 'border border-outline-variant bg-surface-lowest text-on-surface-variant hover:text-on-surface'
            }`}
          >
            <Icon name="grid" size={13} />
            <span className="hidden sm:inline">Grid Overlay</span>
          </button>
          <button
            type="button"
            aria-label={collapsed ? 'Expand battlemap' : 'Collapse battlemap'}
            aria-expanded={!collapsed}
            onClick={() => setCollapsed((v) => !v)}
            className="inline-flex h-8 w-8 items-center justify-center rounded border border-outline-variant bg-surface-lowest text-on-surface hover:bg-surface-low transition-colors duration-state-change ease-state-change"
          >
            <Icon name={collapsed ? 'chevron-down' : 'chevron-up'} size={16} />
          </button>
        </div>
      </div>

      {/* Initiative Order Strip (always visible even when collapsed) */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 sm:px-4 py-1.5 border-b border-outline-variant bg-surface-lowest">
        <div className="flex items-center gap-2 min-w-0 overflow-x-auto">
          <span className="text-[11px] font-bold uppercase tracking-wider text-on-surface-variant shrink-0">
            Round {roundNumber}
          </span>
          <span className="text-outline-variant shrink-0" aria-hidden="true">|</span>
          <ol className="flex items-center gap-1.5 overflow-x-auto py-0.5" aria-label="Initiative order">
            {initiativeOrder.map((c) => {
              const isCurrent = c.id === currentTurnId
              const down = c.current_hp <= 0
              return (
                <li
                  key={c.id}
                  aria-current={isCurrent ? 'true' : undefined}
                  className={`shrink-0 inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-xs tabular-nums border ${
                    isCurrent
                      ? 'border-primary bg-primary text-on-primary font-semibold'
                      : c.side === 'enemy'
                      ? 'border-secondary/40 bg-surface-low text-secondary'
                      : 'border-outline-variant bg-surface-low text-on-surface'
                  } ${down ? 'opacity-40 line-through' : ''}`}
                >
                  <span>{c.initiative}</span>
                  <span className="font-body font-bold">{c.name}</span>
                </li>
              )
            })}
          </ol>
        </div>

        {/* Terrain legend (desktop) */}
        {!collapsed && (
          <div className="hidden lg:flex items-center gap-3 text-[11px] text-on-surface-variant shrink-0">
            <span className="inline-flex items-center gap-1">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-primary/35 border border-primary/60" />
              Reachable
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-warning/30 border border-warning/50" />
              Difficult
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-tertiary/30 border border-tertiary/50" />
              Cover (+2 AC)
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="inline-block h-2.5 w-2.5 rounded-sm bg-on-surface/25 border border-on-surface/40" />
              Blocked
            </span>
          </div>
        )}
      </div>

      {/* Interactive 5-ft Grid Stage */}
      {!collapsed && (
        <div className="relative overflow-x-auto bg-surface-lowest">
          <div
            className={`relative w-full min-w-[540px] max-w-[720px] mx-auto ${themeBg}`}
            style={{ aspectRatio: `${map.width} / ${map.height}` }}
            onMouseLeave={() => setHoveredKey(null)}
          >
            {/* Grid Cells */}
            <div
              className="absolute inset-0 grid"
              style={{
                gridTemplateColumns: `repeat(${map.width}, minmax(0, 1fr))`,
                gridTemplateRows: `repeat(${map.height}, minmax(0, 1fr))`,
              }}
            >
              {map.tiles.map((row, y) =>
                row.map((tile, x) => {
                  const key = tileKey(x, y)
                  const entry = reachable.get(key)
                  const isReachable = Boolean(entry)
                  const isHovered = hoveredKey === key

                  const borderCls = showGrid ? 'border-r border-b border-on-surface/10' : ''
                  const tileTitle =
                    tile === 'obstacle'
                      ? 'Blocked obstacle'
                      : tile === 'cover'
                      ? 'Half cover (+2 AC vs ranged)'
                      : tile === 'difficult'
                      ? `Difficult terrain (10 ft)${entry ? ` · Move here (${entry.cost} ft)` : ''}`
                      : entry
                      ? `Move to (${x}, ${y}) — ${entry.cost} ft`
                      : `(${x}, ${y})`

                  if (isReachable) {
                    return (
                      <button
                        key={key}
                        type="button"
                        aria-label={`Move to (${x}, ${y}), ${entry!.cost} ft`}
                        title={tileTitle}
                        onMouseEnter={() => setHoveredKey(key)}
                        onFocus={() => setHoveredKey(key)}
                        onClick={() => onMove(x, y)}
                        className={`relative transition-colors duration-state-change focus-visible:z-10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-primary ${borderCls} ${tileSurfaceClass(tile)} ${
                          isHovered ? 'bg-primary/35' : 'bg-primary/15 hover:bg-primary/30'
                        }`}
                      >
                        {tile === 'difficult' && (
                          <span aria-hidden="true" className="absolute inset-1 border border-dashed border-warning/40 rounded-sm pointer-events-none" />
                        )}
                        {isHovered && (
                          <span className="pointer-events-none absolute top-0.5 right-0.5 rounded bg-primary px-1 font-mono text-[9px] font-semibold text-on-primary tabular-nums">
                            {entry!.cost}ft
                          </span>
                        )}
                      </button>
                    )
                  }

                  return (
                    <div
                      key={key}
                      title={tileTitle}
                      className={`relative ${borderCls} ${tileSurfaceClass(tile)}`}
                    >
                      {tile === 'obstacle' && (
                        <svg viewBox="0 0 24 24" className="h-full w-full p-1 text-on-surface/40" aria-hidden="true">
                          <path d="M4 18 7 8l5-3 6 4 2 9z" fill="currentColor" opacity="0.55" />
                          <path d="M4 18 7 8l5-3 6 4 2 9z" fill="none" stroke="currentColor" strokeWidth="1.2" />
                        </svg>
                      )}
                      {tile === 'cover' && (
                        <svg viewBox="0 0 24 24" className="h-full w-full p-1.5 text-tertiary/70" aria-hidden="true">
                          <rect x="2" y="7" width="20" height="10" rx="1.5" fill="currentColor" opacity="0.45" />
                          <rect x="2" y="7" width="20" height="10" rx="1.5" fill="none" stroke="currentColor" strokeWidth="1.4" />
                        </svg>
                      )}
                      {tile === 'difficult' && (
                        <svg viewBox="0 0 24 24" className="h-full w-full p-1 text-warning/50" aria-hidden="true">
                          <path d="M4 16c2-3 4 0 6-3s4 0 6-3 3 0 4-2" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                          <path d="M4 20c2-2 4 0 6-2s4 0 6-2 3 0 4-1" fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
                        </svg>
                      )}
                    </div>
                  )
                }),
              )}
            </div>

            {/* Hover Movement Path SVG */}
            {hoveredEntry && hoveredEntry.path.length >= 2 && (
              <svg
                viewBox={`0 0 ${map.width} ${map.height}`}
                className="pointer-events-none absolute inset-0 h-full w-full z-10"
                aria-hidden="true"
              >
                <polyline
                  fill="none"
                  stroke="rgb(var(--sc-primary))"
                  strokeWidth="0.12"
                  strokeDasharray="0.22 0.16"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  points={hoveredEntry.path.map(([px, py]) => `${px + 0.5},${py + 0.5}`).join(' ')}
                />
                <circle
                  cx={hoveredEntry.x + 0.5}
                  cy={hoveredEntry.y + 0.5}
                  r="0.16"
                  fill="rgb(var(--sc-primary))"
                />
              </svg>
            )}

            {/* Range/targeting line to selected enemy */}
            {player &&
              selectedEnemy &&
              player.x != null &&
              player.y != null &&
              selectedEnemy.x != null &&
              selectedEnemy.y != null &&
              !hoveredEntry && (
                <svg
                  viewBox={`0 0 ${map.width} ${map.height}`}
                  className="pointer-events-none absolute inset-0 h-full w-full z-[5]"
                  aria-hidden="true"
                >
                  <line
                    x1={player.x + 0.5}
                    y1={player.y + 0.5}
                    x2={selectedEnemy.x + 0.5}
                    y2={selectedEnemy.y + 0.5}
                    stroke="rgb(var(--sc-secondary) / 0.45)"
                    strokeWidth="0.07"
                    strokeDasharray="0.18 0.18"
                  />
                </svg>
              )}

            {/* Combatant Tokens */}
            {tokens.map((c) => {
              if (c.x == null || c.y == null) return null
              const isCurrent = c.id === currentTurnId
              const isEnemy = c.side === 'enemy'
              const isSelected = isEnemy && selectedEnemy?.id === c.id
              const down = c.current_hp <= 0
              const leftPct = ((c.x + 0.5) / map.width) * 100
              const topPct = ((c.y + 0.5) / map.height) * 100

              const ringCls = isCurrent
                ? 'ring-2 ring-primary ring-offset-2 ring-offset-surface'
                : isSelected
                ? 'ring-2 ring-secondary ring-offset-2 ring-offset-surface'
                : isEnemy
                ? 'ring-2 ring-secondary/70'
                : 'ring-2 ring-outline-variant'

              const discCls = isEnemy
                ? 'bg-secondary text-on-secondary'
                : 'bg-primary text-on-primary'

              return (
                <button
                  key={c.id}
                  type="button"
                  disabled={down && isEnemy}
                  onClick={() => {
                    if (isEnemy && !down) setSelectedEnemyId(c.id)
                  }}
                  style={{ left: `${leftPct}%`, top: `${topPct}%` }}
                  aria-label={`${c.name} token, HP ${c.current_hp} of ${c.max_hp}${isCurrent ? ', active turn' : ''}${down ? ', defeated' : ''}`}
                  title={`${c.name} — HP ${c.current_hp}/${c.max_hp}`}
                  className={`absolute -translate-x-1/2 -translate-y-1/2 flex flex-col items-center gap-0.5 transition-transform duration-state-change ease-state-change focus-visible:outline-none ${
                    isCurrent ? 'z-30' : isSelected ? 'z-[25]' : 'z-20'
                  } hover:z-40 ${
                    down ? 'opacity-35 grayscale cursor-default' : isEnemy ? 'hover:scale-105 cursor-pointer' : 'cursor-default'
                  }`}
                >
                  <div
                    className={`flex h-9 w-9 sm:h-10 sm:w-10 items-center justify-center rounded-full border-2 border-surface-lowest font-headline text-sm font-bold ${discCls} ${ringCls}`}
                  >
                    {initials(c.name)}
                  </div>
                  <div
                    className={`max-w-[54px] sm:max-w-[64px] truncate px-1 py-0.5 rounded font-mono text-[9px] sm:text-[10px] font-semibold tabular-nums leading-none whitespace-nowrap border ${
                      isCurrent
                        ? 'bg-primary text-on-primary border-primary'
                        : isEnemy
                        ? 'bg-secondary text-on-secondary border-secondary'
                        : 'bg-surface-lowest text-on-surface border-outline-variant'
                    }`}
                  >
                    {compactTokenLabel(c.name, c.current_hp)}
                  </div>
                  <div className="w-10 h-1 rounded-full bg-surface-lowest/90 overflow-hidden border border-on-surface/15">
                    <div
                      className={`h-full ${hpBarTone(c.current_hp, c.max_hp)}`}
                      style={{ width: `${Math.max(0, Math.min(100, (c.current_hp / c.max_hp) * 100))}%` }}
                    />
                  </div>
                </button>
              )
            })}
          </div>
        </div>
      )}

      {/* Tactical Action Dock */}
      <div
        className="flex flex-wrap items-center justify-between gap-2 px-3 sm:px-4 py-2.5 border-t border-outline-variant bg-surface-low"
        aria-label="Combat status"
      >
        <div className="flex flex-wrap items-center gap-2 min-w-0">
          <span className="inline-flex items-center gap-1.5 text-xs font-bold text-on-surface">
            <span
              className={`inline-block h-2 w-2 rounded-full ${isPlayerTurn ? 'bg-primary' : 'bg-secondary'}`}
              aria-hidden="true"
            />
            {isPlayerTurn
              ? 'Your turn'
              : currentTurnCombatant
              ? `${currentTurnCombatant.name}'s turn`
              : 'Preparing the encounter…'}
          </span>

          {isPlayerTurn && selectedEnemy && (
            <span className="font-mono text-xs text-on-surface-variant tabular-nums">
              Target: <strong className="text-on-surface font-body">{selectedEnemy.name}</strong>
              {targetDist != null && ` · ${targetDist} ft`}
              {targetInCover && ' · Half Cover (+2 AC)'}
            </span>
          )}

          {isPlayerTurn && player && (() => {
            const spent = player.spent_actions ?? []
            const actionSpent = spent.includes('action')
            const attacksUsed = spent.filter((s) => s === 'attack').length
            const remainingAttacks = actionSpent ? Math.max(0, maxAttacks - attacksUsed) : maxAttacks
            const actionAvailable = !actionSpent || (attacksUsed > 0 && remainingAttacks > 0)
            const bonusSpent = spent.includes('bonus')
            return (
              <div className="flex items-center gap-1.5 text-[11px] font-mono tabular-nums" aria-label="Turn economy">
                <span
                  className={`rounded border px-1.5 py-0.5 ${
                    actionAvailable
                      ? 'border-primary/40 bg-primary/10 text-primary'
                      : 'border-outline-variant bg-surface-container text-on-surface-variant line-through opacity-70'
                  }`}
                >
                  Action{actionAvailable ? (attacksUsed > 0 && maxAttacks > 1 ? ` (${remainingAttacks} atk)` : '') : ' used'}
                </span>
                <span
                  className={`rounded border px-1.5 py-0.5 ${
                    !bonusSpent
                      ? 'border-tertiary/40 bg-tertiary/10 text-tertiary'
                      : 'border-outline-variant bg-surface-container text-on-surface-variant line-through opacity-70'
                  }`}
                >
                  Bonus{bonusSpent ? ' used' : ''}
                </span>
              </div>
            )
          })()}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isPlayerTurn && player && selectedEnemy && (() => {
            const spent = player.spent_actions ?? []
            const actionSpent = spent.includes('action')
            const attacksUsed = spent.filter((s) => s === 'attack').length
            const canAttackAction = !actionSpent || (attacksUsed > 0 && attacksUsed < maxAttacks)
            const dockAttacks = visibleAttacks(player.attacks).slice(0, 3)
            return (
            <>
              {dockAttacks.map((atk) => {
                const range = attackRangeFt(atk)
                const outOfRange = hasServerPositions && targetDist != null && targetDist > range
                const disabled = busy || outOfRange || !canAttackAction
                return (
                  <button
                    key={atk.name}
                    type="button"
                    disabled={disabled}
                    title={
                      !canAttackAction
                        ? 'Action already used this turn — click End Turn'
                        : outOfRange
                        ? `${selectedEnemy.name} is ${targetDist} ft away (${atk.name} range ${range} ft) — move closer`
                        : `Attack ${selectedEnemy.name} with ${atk.name} (range ${range} ft)`
                    }
                    onClick={() => onAttack(player.id, selectedEnemy.id, atk, hasServerPositions)}
                    className={`inline-flex items-center gap-1.5 rounded border px-2.5 py-1.5 text-xs font-bold transition-colors duration-state-change ${
                      disabled
                        ? 'border-outline-variant bg-surface-container text-on-surface-variant opacity-60 cursor-not-allowed'
                        : 'border-secondary bg-secondary text-on-secondary hover:opacity-90'
                    }`}
                  >
                    <InlineIcon name={atk.ranged ? 'bow' : 'sword'} />
                    <span>{atk.name}</span>
                    <span className="font-mono tabular-nums opacity-90">
                      +{atk.attack_bonus}
                    </span>
                  </button>
                )
              })}
              {onOpenSpells && (
                <button
                  type="button"
                  className="btn-secondary text-xs px-3 py-1.5"
                  onClick={onOpenSpells}
                  disabled={busy}
                  title="Open Spellbook to cast a spell"
                >
                  <InlineIcon name="wand" /> Spells
                </button>
              )}
              <button
                type="button"
                className="btn-primary text-xs px-3 py-1.5"
                onClick={onOpenActions}
                disabled={busy}
                title="Grapple, Shove, Dodge, Dash, Disengage, Help, and more"
              >
                <InlineIcon name="target" /> Actions
              </button>
              <button
                type="button"
                className="btn-secondary text-xs px-3 py-1.5"
                onClick={onNextTurn}
                disabled={busy}
              >
                End Turn
              </button>
            </>
            )
          })()}

          {!isPlayerTurn && currentTurnCombatant?.side === 'enemy' && (
            <>
              <button
                type="button"
                className="btn-primary text-xs px-3 py-1.5"
                disabled={busy}
                onClick={onResolveEnemyTurn}
              >
                <InlineIcon name="sword" /> Resolve {currentTurnCombatant.name}&apos;s Turn
              </button>
              <button
                type="button"
                className="btn-secondary text-xs px-3 py-1.5"
                disabled={busy}
                onClick={onNextTurn}
              >
                Skip Turn
              </button>
            </>
          )}
        </div>
      </div>
    </section>
  )
}
