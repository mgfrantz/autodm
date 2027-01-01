"""
Tactical combat battlemap engine — pure 5e 5-ft square grid rules.

Implements deterministic grid geometry, movement budgeting, cover checks,
opportunity-attack detection, push resolution, and themed map generation.
No database or LLM dependencies.

Movement rules (stated explicitly for formal verification):
- Grid squares are 5 ft on a side (``FEET_PER_SQUARE = 5``).
- Distance uses 5e Chebyshev metric: ``max(|dx|, |dy|) * 5`` ft.
- Passable tiles are ``floor`` (5 ft, or 10 ft when scene terrain is difficult)
  and ``difficult`` (always 10 ft). ``cover`` and ``obstacle`` are impassable.
- 8-directional stepping is allowed, with **no diagonal corner-cutting**: a
  diagonal step ``(dx, dy)`` requires **both** orthogonal neighbors
  ``(x + dx, y)`` and ``(x, y + dy)`` to be passable and not occupied by a
  living enemy.
- Living enemies cannot be entered or passed through.
- Living allies cost 10 ft (difficult terrain) to pass through and cannot be
  ended on.
- Moving out of a living, non-incapacitated enemy's 5-ft reach without taking
  the Disengage action triggers an opportunity-attack warning.
- Half cover applies (+2 AC vs ranged attacks) when any orthogonal neighbor of
  the target is a ``cover`` tile.
"""
from __future__ import annotations

import hashlib
import heapq
import random
from collections import deque
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

from app.engine import environment as environment_mod

if TYPE_CHECKING:
    from app.engine.combat import Attack, Combatant, Encounter

TILE_FLOOR = "floor"
TILE_DIFFICULT = "difficult"
TILE_COVER = "cover"
TILE_OBSTACLE = "obstacle"

PASSABLE_TILES = frozenset({TILE_FLOOR, TILE_DIFFICULT})
VALID_TILES = frozenset({TILE_FLOOR, TILE_DIFFICULT, TILE_COVER, TILE_OBSTACLE})
FEET_PER_SQUARE = 5
REACH_WEAPON_HINTS = ("glaive", "halberd", "lance", "pike", "whip")

THEMES = (
    "forest",
    "dungeon",
    "bridge",
    "cavern",
    "tavern",
    "ruins",
    "ice",
    "plains",
)

_STEPS_8 = (
    (1, 0),
    (-1, 0),
    (0, 1),
    (0, -1),
    (1, 1),
    (1, -1),
    (-1, 1),
    (-1, -1),
)


@dataclass
class BattleMap:
    """A 5-ft square tactical grid for a combat encounter."""

    width: int = 12
    height: int = 8
    theme: str = "dungeon"
    label: str = "Battleground"
    tiles: list[list[str]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.tiles is None:
            self.tiles = [[TILE_FLOOR for _ in range(self.width)] for _ in range(self.height)]

    def in_bounds(self, x: int, y: int) -> bool:
        return 0 <= x < self.width and 0 <= y < self.height

    def tile_at(self, x: int, y: int) -> str:
        if not self.in_bounds(x, y):
            raise IndexError(f"Tile ({x}, {y}) is out of bounds for {self.width}x{self.height} map")
        return self.tiles[y][x]

    def to_dict(self) -> dict:
        return {
            "width": self.width,
            "height": self.height,
            "theme": self.theme,
            "label": self.label,
            "tiles": [list(row) for row in self.tiles],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "BattleMap":
        width = int(data.get("width", 12))
        height = int(data.get("height", 8))
        raw_tiles = data.get("tiles")
        if isinstance(raw_tiles, list) and len(raw_tiles) == height:
            tiles = [
                [t if t in VALID_TILES else TILE_FLOOR for t in row[:width]]
                + [TILE_FLOOR] * max(0, width - len(row))
                for row in raw_tiles
            ]
        else:
            tiles = [[TILE_FLOOR for _ in range(width)] for _ in range(height)]
        return cls(
            width=width,
            height=height,
            theme=str(data.get("theme", "dungeon")),
            label=str(data.get("label", "Battleground")),
            tiles=tiles,
        )


@dataclass
class MoveResult:
    """Outcome of a validated grid move."""

    combatant_id: str
    combatant_name: str
    from_pos: tuple[int, int]
    to_pos: tuple[int, int]
    cost_ft: int
    remaining_movement_ft: int
    path: list[tuple[int, int]]
    provoked_opportunity_from: list[str]
    description: str

    def to_dict(self) -> dict:
        return {
            "combatant_id": self.combatant_id,
            "combatant_name": self.combatant_name,
            "from_pos": list(self.from_pos),
            "to_pos": list(self.to_pos),
            "cost_ft": self.cost_ft,
            "remaining_movement_ft": self.remaining_movement_ft,
            "path": [list(p) for p in self.path],
            "provoked_opportunity_from": list(self.provoked_opportunity_from),
            "description": self.description,
        }


def distance_feet(ax: int, ay: int, bx: int, by: int) -> int:
    """5e Chebyshev grid distance in feet."""
    return max(abs(ax - bx), abs(ay - by)) * FEET_PER_SQUARE


def is_passable(tile: str) -> bool:
    """True if a creature can stand on or traverse this tile type."""
    return tile in PASSABLE_TILES


def tile_move_cost(tile: str, global_difficult: bool = False) -> int:
    """Movement cost in feet to enter a tile."""
    if tile == TILE_DIFFICULT or global_difficult:
        return 10
    return 5


def has_half_cover(battlemap: BattleMap, x: int, y: int) -> bool:
    """True if any in-bounds orthogonal neighbor of (x, y) is a cover tile."""
    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        nx, ny = x + dx, y + dy
        if battlemap.in_bounds(nx, ny) and battlemap.tile_at(nx, ny) == TILE_COVER:
            return True
    return False


def attack_range_ft(attack: "Attack") -> int:
    """Effective attack range in feet (60 ranged, 10 reach melee, 5 standard melee)."""
    if getattr(attack, "ranged", False):
        return 60
    name = (getattr(attack, "name", "") or "").lower()
    if any(hint in name for hint in REACH_WEAPON_HINTS):
        return 10
    return 5


def _is_global_difficult(env: Optional[environment_mod.Environment]) -> bool:
    if env is None:
        return False
    rule = environment_mod.TERRAIN_RULES.get(env.terrain, environment_mod.TERRAIN_RULES["normal"])
    return rule.movement_cost > 1.0


def find_reachable_tiles(
    battlemap: BattleMap,
    actor: "Combatant",
    combatants: list["Combatant"],
    global_difficult: bool = False,
) -> dict[tuple[int, int], tuple[int, list[tuple[int, int]]]]:
    """Return all valid ending tiles reachable within ``actor.available_movement``.

    Maps ``(x, y) -> (cost_ft, path)`` where ``path`` starts at ``(actor.x, actor.y)``
    and ends at ``(x, y)``. The starting square and occupied living-creature squares
    are excluded from the returned dictionary.
    """
    if (
        actor.x is None
        or actor.y is None
        or not actor.is_alive
        or actor.is_incapacitated
        or not battlemap.in_bounds(actor.x, actor.y)
    ):
        return {}

    budget = actor.available_movement
    if budget <= 0:
        return {}

    start = (actor.x, actor.y)
    enemies: set[tuple[int, int]] = set()
    allies: set[tuple[int, int]] = set()
    for c in combatants:
        if c.id == actor.id or not c.is_alive or c.x is None or c.y is None:
            continue
        pos = (c.x, c.y)
        if c.side != actor.side:
            enemies.add(pos)
        else:
            allies.add(pos)

    def _can_enter(px: int, py: int) -> bool:
        if not battlemap.in_bounds(px, py):
            return False
        if not is_passable(battlemap.tile_at(px, py)):
            return False
        if (px, py) in enemies:
            return False
        return True

    best_cost: dict[tuple[int, int], int] = {start: 0}
    best_path: dict[tuple[int, int], list[tuple[int, int]]] = {start: [start]}
    heap: list[tuple[int, int, int]] = [(0, start[0], start[1])]

    while heap:
        cost, x, y = heapq.heappop(heap)
        if cost > best_cost.get((x, y), budget + 1):
            continue
        for dx, dy in _STEPS_8:
            nx, ny = x + dx, y + dy
            if not _can_enter(nx, ny):
                continue
            # Prevent diagonal corner-cutting around impassable tiles or enemies.
            if dx != 0 and dy != 0:
                if not (_can_enter(x + dx, y) and _can_enter(x, y + dy)):
                    continue
            step_cost = tile_move_cost(battlemap.tile_at(nx, ny), global_difficult=global_difficult)
            if (nx, ny) in allies:
                # Moving through an ally's space is difficult terrain (10 ft minimum).
                step_cost = max(step_cost, 10)
            new_cost = cost + step_cost
            if new_cost > budget:
                continue
            if new_cost < best_cost.get((nx, ny), budget + 1):
                best_cost[(nx, ny)] = new_cost
                best_path[(nx, ny)] = best_path[(x, y)] + [(nx, ny)]
                heapq.heappush(heap, (new_cost, nx, ny))

    occupied = enemies | allies
    return {
        pos: (cost, best_path[pos])
        for pos, cost in best_cost.items()
        if pos != start and pos not in occupied
    }


def move_combatant(
    encounter: "Encounter",
    combatant: "Combatant",
    to_x: int,
    to_y: int,
) -> MoveResult:
    """Validate and apply a grid move for ``combatant`` inside ``encounter``.

    Raises ``ValueError`` without mutating state if the move is invalid.
    """
    battlemap = encounter.battlemap
    if battlemap is None:
        raise ValueError("This encounter does not have a tactical battlemap.")
    if not combatant.is_alive:
        raise ValueError(f"{combatant.name} is defeated and cannot move.")
    if combatant.is_incapacitated:
        raise ValueError(f"{combatant.name} is incapacitated and cannot move.")
    if combatant.x is None or combatant.y is None:
        raise ValueError(f"{combatant.name} has no position on the battlemap.")
    if not battlemap.in_bounds(to_x, to_y):
        raise ValueError(f"Destination ({to_x}, {to_y}) is out of bounds.")
    if (to_x, to_y) == (combatant.x, combatant.y):
        raise ValueError("Destination must differ from current position.")

    tile = battlemap.tile_at(to_x, to_y)
    if not is_passable(tile):
        raise ValueError(f"Destination ({to_x}, {to_y}) is blocked ({tile}).")

    global_difficult = _is_global_difficult(encounter.environment)
    reachable = find_reachable_tiles(
        battlemap,
        combatant,
        encounter.combatants,
        global_difficult=global_difficult,
    )
    entry = reachable.get((to_x, to_y))
    if entry is None:
        raise ValueError(
            f"{combatant.name} cannot reach ({to_x}, {to_y}) with "
            f"{combatant.available_movement} ft remaining."
        )

    cost_ft, path = entry
    old_x, old_y = combatant.x, combatant.y

    provoked: list[str] = []
    if not combatant.disengaging:
        for foe in encounter.combatants:
            if (
                not foe.is_alive
                or foe.side == combatant.side
                or foe.is_incapacitated
                or foe.x is None
                or foe.y is None
            ):
                continue
            was_adjacent = distance_feet(old_x, old_y, foe.x, foe.y) <= 5
            now_away = distance_feet(to_x, to_y, foe.x, foe.y) > 5
            if was_adjacent and now_away:
                provoked.append(foe.name)

    combatant.x = to_x
    combatant.y = to_y
    combatant.movement_used += cost_ft
    remaining = combatant.available_movement

    if provoked:
        names = ", ".join(provoked)
        description = (
            f"{combatant.name} moves {cost_ft} ft to ({to_x}, {to_y}) "
            f"({remaining} ft left) — provokes opportunity attack from {names}!"
        )
    else:
        description = (
            f"{combatant.name} moves {cost_ft} ft to ({to_x}, {to_y}) "
            f"({remaining} ft left)."
        )
    encounter.log.append(description)

    return MoveResult(
        combatant_id=combatant.id,
        combatant_name=combatant.name,
        from_pos=(old_x, old_y),
        to_pos=(to_x, to_y),
        cost_ft=cost_ft,
        remaining_movement_ft=remaining,
        path=path,
        provoked_opportunity_from=provoked,
        description=description,
    )


def _sign(v: int) -> int:
    if v > 0:
        return 1
    if v < 0:
        return -1
    return 0


def push_combatant(
    encounter: "Encounter",
    attacker: "Combatant",
    target: "Combatant",
    feet: int = 5,
) -> Optional[tuple[int, int]]:
    """Push ``target`` away from ``attacker`` along the grid if space permits."""
    battlemap = encounter.battlemap
    if (
        battlemap is None
        or attacker.x is None
        or attacker.y is None
        or target.x is None
        or target.y is None
    ):
        return None

    sx = _sign(target.x - attacker.x)
    sy = _sign(target.y - attacker.y)
    if sx == 0 and sy == 0:
        sx = 1

    occupied = {
        (c.x, c.y)
        for c in encounter.combatants
        if c.id != target.id and c.is_alive and c.x is not None and c.y is not None
    }

    steps = max(0, feet // FEET_PER_SQUARE)
    cur_x, cur_y = target.x, target.y
    moved = False
    for _ in range(steps):
        nx, ny = cur_x + sx, cur_y + sy
        if (
            not battlemap.in_bounds(nx, ny)
            or not is_passable(battlemap.tile_at(nx, ny))
            or (nx, ny) in occupied
        ):
            break
        cur_x, cur_y = nx, ny
        moved = True

    if not moved:
        return None
    target.x = cur_x
    target.y = cur_y
    return (cur_x, cur_y)


def infer_theme(
    location: str,
    environment: Optional[environment_mod.Environment] = None,
) -> str:
    """Choose a battlemap theme from the location name and active environment."""
    loc = (location or "").lower()
    if any(k in loc for k in ("bridge", "gorge", "pass", "crossing", "ford")):
        return "bridge"
    if any(k in loc for k in ("forest", "wood", "grove", "glade", "thicket", "jungle")):
        return "forest"
    if any(k in loc for k in ("cave", "cavern", "mine", "tunnel", "grotto", "underdark")):
        return "cavern"
    if any(k in loc for k in ("tavern", "inn", "hall", "feast", "hearth", "cellar")):
        return "tavern"
    if any(k in loc for k in ("ruin", "temple", "keep", "castle", "tower", "crypt", "shrine")):
        return "ruins"
    if any(k in loc for k in ("snow", "glacier", "frost", "ice", "tundra", "peak")):
        return "ice"
    if any(k in loc for k in ("plain", "road", "field", "valley", "meadow", "steppe", "trail")):
        return "plains"

    if environment is not None:
        terrain = (environment.terrain or "").lower()
        if terrain == "ice":
            return "ice"
        if terrain == "undergrowth":
            return "forest"
        if terrain == "rubble":
            return "ruins"
        if terrain == "water":
            return "bridge"
    return "dungeon"


def _ensure_connected_path(
    battlemap: BattleMap,
    start: tuple[int, int],
    goal: tuple[int, int],
) -> None:
    """Guarantee a passable orthogonal path exists between ``start`` and ``goal``."""
    queue = deque([start])
    visited = {start}
    while queue:
        x, y = queue.popleft()
        if (x, y) == goal:
            return
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if (
                battlemap.in_bounds(nx, ny)
                and (nx, ny) not in visited
                and is_passable(battlemap.tile_at(nx, ny))
            ):
                visited.add((nx, ny))
                queue.append((nx, ny))

    # Carve a simple L-shaped floor corridor if theme generation walled off goal.
    cx, cy = start
    gx, gy = goal
    while cx != gx:
        battlemap.tiles[cy][cx] = TILE_FLOOR
        cx += _sign(gx - cx)
    while cy != gy:
        battlemap.tiles[cy][cx] = TILE_FLOOR
        cy += _sign(gy - cy)
    battlemap.tiles[gy][gx] = TILE_FLOOR


def _fill_theme_features(tiles: list[list[str]], theme: str, rng: random.Random) -> None:
    """Populate thematic cover, difficult terrain, and obstacle features."""
    height = len(tiles)
    width = len(tiles[0]) if height else 0
    if width < 6 or height < 4:
        return

    def set_tile(x: int, y: int, kind: str) -> None:
        if 0 <= x < width and 0 <= y < height:
            tiles[y][x] = kind

    if theme == "bridge":
        # Narrow stone bridge across middle rows with low parapet cover.
        for x in range(3, width - 3):
            set_tile(x, 0, TILE_OBSTACLE)
            set_tile(x, height - 1, TILE_OBSTACLE)
        set_tile(width // 2 - 1, 2, TILE_COVER)
        set_tile(width // 2 + 1, height - 3, TILE_COVER)
        set_tile(width // 2, 3, TILE_DIFFICULT)
        set_tile(width // 2, 4, TILE_DIFFICULT)
    elif theme == "forest":
        # Scattered trees (obstacles), thickets (difficult), and fallen logs (cover).
        candidates = [(x, y) for x in range(4, width - 3) for y in range(1, height - 1)]
        rng.shuffle(candidates)
        for x, y in candidates[:4]:
            set_tile(x, y, TILE_OBSTACLE)
        for x, y in candidates[4:8]:
            set_tile(x, y, TILE_COVER)
        for x, y in candidates[8:13]:
            set_tile(x, y, TILE_DIFFICULT)
    elif theme == "cavern":
        for x in range(width):
            if rng.random() < 0.35:
                set_tile(x, 0, TILE_OBSTACLE)
            if rng.random() < 0.35:
                set_tile(x, height - 1, TILE_OBSTACLE)
        set_tile(5, 2, TILE_OBSTACLE)
        set_tile(6, height - 3, TILE_OBSTACLE)
        set_tile(4, 5, TILE_COVER)
        set_tile(7, 2, TILE_COVER)
        for x, y in ((5, 3), (6, 3), (5, 4)):
            set_tile(x, y, TILE_DIFFICULT)
    elif theme == "tavern":
        # Tables (cover) and hearth/pillar obstacles leaving aisles.
        for tx, ty in ((4, 2), (4, 5), (7, 2), (7, 5)):
            set_tile(tx, ty, TILE_COVER)
        set_tile(6, 0, TILE_OBSTACLE)
        set_tile(6, height - 1, TILE_OBSTACLE)
        set_tile(5, 4, TILE_DIFFICULT)
    elif theme == "ruins":
        for px, py in ((4, 1), (4, 6), (7, 1), (7, 6)):
            set_tile(px, py, TILE_OBSTACLE)
        for cx, cy in ((5, 3), (6, 4)):
            set_tile(cx, cy, TILE_COVER)
        for dx, dy in ((5, 2), (6, 2), (5, 5), (6, 5)):
            set_tile(dx, dy, TILE_DIFFICULT)
    elif theme == "ice":
        # Frozen patches (difficult) and ice boulders (obstacle/cover).
        for x in range(4, width - 4):
            for y in range(2, height - 2):
                if (x + y) % 2 == 0:
                    set_tile(x, y, TILE_DIFFICULT)
        set_tile(5, 1, TILE_COVER)
        set_tile(6, height - 2, TILE_COVER)
        set_tile(6, 3, TILE_OBSTACLE)
    elif theme == "plains":
        # Wide open ground with sparse boulders/hedges and tall grass.
        set_tile(5, 2, TILE_COVER)
        set_tile(7, 5, TILE_COVER)
        set_tile(6, 4, TILE_DIFFICULT)
        set_tile(5, 5, TILE_DIFFICULT)
        set_tile(8, 2, TILE_OBSTACLE)
    else:  # dungeon
        for px, py in ((4, 2), (4, 5), (7, 2), (7, 5)):
            set_tile(px, py, TILE_OBSTACLE)
        set_tile(5, 4, TILE_COVER)
        set_tile(6, 3, TILE_COVER)
        set_tile(5, 1, TILE_DIFFICULT)
        set_tile(6, 6, TILE_DIFFICULT)


def _assign_positions(
    battlemap: BattleMap,
    combatants: list["Combatant"],
) -> None:
    """Place players on the west flank and enemies on the east flank."""
    players = [c for c in combatants if c.side == "player"]
    enemies = [c for c in combatants if c.side != "player"]
    used: set[tuple[int, int]] = set()

    def _place_group(group: list["Combatant"], cols: list[int]) -> None:
        if not group:
            return
        mid_y = battlemap.height // 2
        row_order = sorted(range(battlemap.height), key=lambda r: (abs(r - mid_y), r))
        slots: list[tuple[int, int]] = []
        for col in cols:
            if 0 <= col < battlemap.width:
                for row in row_order:
                    slots.append((col, row))
        # Fallback to any remaining grid cell for very large encounters.
        for x in range(battlemap.width):
            for y in range(battlemap.height):
                if (x, y) not in slots:
                    slots.append((x, y))

        for combatant in group:
            chosen = next((pos for pos in slots if pos not in used), (0, 0))
            combatant.x, combatant.y = chosen
            used.add(chosen)
            battlemap.tiles[chosen[1]][chosen[0]] = TILE_FLOOR

    _place_group(players, [2, 1, 3, 0])
    _place_group(enemies, [8, 9, 7, 10, 11])


def generate_battlemap(
    location: str,
    environment: Optional[environment_mod.Environment],
    combatants: list["Combatant"],
    width: int = 12,
    height: int = 8,
) -> BattleMap:
    """Generate a deterministic themed tactical battlemap and place combatants."""
    theme = infer_theme(location, environment)
    seed_input = f"{location}|{theme}|{len(combatants)}|{width}x{height}"
    seed = int(hashlib.sha256(seed_input.encode("utf-8")).hexdigest()[:8], 16)
    rng = random.Random(seed)

    tiles = [[TILE_FLOOR for _ in range(width)] for _ in range(height)]
    _fill_theme_features(tiles, theme, rng)

    label = (location or "").strip() or f"{theme.title()} Skirmish"
    battlemap = BattleMap(width=width, height=height, theme=theme, label=label, tiles=tiles)
    _assign_positions(battlemap, combatants)

    players = [c for c in combatants if c.side == "player" and c.x is not None and c.y is not None]
    enemies = [c for c in combatants if c.side != "player" and c.x is not None and c.y is not None]
    if players:
        anchor = (players[0].x, players[0].y)
        for enemy in enemies:
            _ensure_connected_path(battlemap, anchor, (enemy.x, enemy.y))
        for ally in players[1:]:
            _ensure_connected_path(battlemap, anchor, (ally.x, ally.y))

    return battlemap


def choose_enemy_step(
    encounter: "Encounter",
    enemy: "Combatant",
    target: "Combatant",
) -> Optional[tuple[int, int]]:
    """Choose the reachable tile bringing ``enemy`` strictly closer to ``target``."""
    battlemap = encounter.battlemap
    if (
        battlemap is None
        or enemy.x is None
        or enemy.y is None
        or target.x is None
        or target.y is None
    ):
        return None

    current_dist = distance_feet(enemy.x, enemy.y, target.x, target.y)
    reachable = find_reachable_tiles(
        battlemap,
        enemy,
        encounter.combatants,
        global_difficult=_is_global_difficult(encounter.environment),
    )
    if not reachable:
        return None

    best_pos: Optional[tuple[int, int]] = None
    best_key: Optional[tuple[int, int]] = None
    for (tx, ty), (cost, _path) in reachable.items():
        dist = distance_feet(tx, ty, target.x, target.y)
        if dist >= current_dist:
            continue
        key = (dist, cost)
        if best_key is None or key < best_key:
            best_key = key
            best_pos = (tx, ty)
    return best_pos
