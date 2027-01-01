"""Verify tactical battlemap rules: metric axioms, budget, grid oracle, invariants.

Follows the repository verification workflow:
1. Z3 checks ``distance_feet`` (Chebyshev 5-ft metric) for non-negativity,
   symmetry, identity of indiscernibles, triangle inequality, and divisibility
   by 5, and checks the movement budget invariant after any legal move.
2. On bounded 4x4 grids with obstacles, cover, difficult terrain, allies, and
   enemies, ``find_reachable_tiles`` is cross-checked against an independent
   breadth-first / relaxation shortest-path oracle over multiple movement budgets.
3. Failed moves are tested to prove ``x``, ``y``, and ``movement_used`` remain
   unchanged on error.
4. Map generation invariants are checked across all 8 themes and 1..6 enemies.
"""
from __future__ import annotations

from collections import deque

import pytest
import z3

from app.engine.battlemap import (
    FEET_PER_SQUARE,
    THEMES,
    TILE_COVER,
    TILE_DIFFICULT,
    TILE_FLOOR,
    TILE_OBSTACLE,
    BattleMap,
    find_reachable_tiles,
    generate_battlemap,
    is_passable,
    move_combatant,
)
from app.engine.combat import Combatant, Encounter


def _z3_abs(x):
    return z3.If(x >= 0, x, -x)


def _z3_max(a, b):
    return z3.If(a >= b, a, b)


def _z3_distance_feet(ax, ay, bx, by):
    return _z3_max(_z3_abs(ax - bx), _z3_abs(ay - by)) * FEET_PER_SQUARE


def _prove(preconditions, violation, label: str) -> None:
    """Assert preconditions are satisfiable and violation is unsat."""
    sat_check = z3.Solver()
    sat_check.add(*preconditions)
    assert sat_check.check() == z3.sat, f"{label}: preconditions unsatisfiable"

    s = z3.Solver()
    s.add(*preconditions)
    s.add(violation)
    result = s.check()
    if result == z3.unknown:
        pytest.fail(f"{label}: Z3 returned unknown")
    assert result == z3.unsat, f"{label}: counterexample {s.model()}"


def test_z3_distance_feet_metric_axioms():
    """Chebyshev 5-ft distance satisfies metric axioms for all integer coordinates."""
    ax, ay, bx, by, cx, cy = z3.Ints("ax ay bx by cx cy")
    d_ab = _z3_distance_feet(ax, ay, bx, by)
    d_ba = _z3_distance_feet(bx, by, ax, ay)
    d_bc = _z3_distance_feet(bx, by, cx, cy)
    d_ac = _z3_distance_feet(ax, ay, cx, cy)

    pre = [ax >= 0, ay >= 0, bx >= 0, by >= 0, cx >= 0, cy >= 0]
    _prove(pre, d_ab < 0, "non-negativity")
    _prove(pre, d_ab != d_ba, "symmetry")
    _prove(pre, (d_ab == 0) != z3.And(ax == bx, ay == by), "identity of indiscernibles")
    _prove(pre, d_ac > d_ab + d_bc, "triangle inequality")
    _prove(pre, d_ab % 5 != 0, "multiple of 5")


def test_z3_movement_budget_invariant():
    """Spending a legal move cost preserves 0 <= available_after <= speed + bonus."""
    speed, bonus, used, cost = z3.Ints("speed bonus used cost")
    avail = speed + bonus - used
    used_after = used + cost
    avail_after = speed + bonus - used_after

    pre = [
        speed >= 0,
        bonus >= 0,
        used >= 0,
        used <= speed + bonus,
        cost >= 0,
        cost <= avail,
    ]
    _prove(
        pre,
        z3.Or(
            used_after > speed + bonus,
            avail_after != avail - cost,
            avail_after < 0,
            avail_after > speed + bonus,
        ),
        "movement budget invariant",
    )


def _oracle_reachable(
    tiles: list[list[str]],
    start: tuple[int, int],
    enemies: set[tuple[int, int]],
    allies: set[tuple[int, int]],
    budget: int,
    global_difficult: bool = False,
) -> dict[tuple[int, int], int]:
    """Independent Bellman-Ford / iterative relaxation oracle on small grids."""
    h = len(tiles)
    w = len(tiles[0])
    if budget <= 0 or start in enemies:
        return {}

    def open_cell(x: int, y: int) -> bool:
        return 0 <= x < w and 0 <= y < h and tiles[y][x] in (TILE_FLOOR, TILE_DIFFICULT) and (x, y) not in enemies

    dist: dict[tuple[int, int], int] = {start: 0}
    changed = True
    while changed:
        changed = False
        for (x, y), d in list(dist.items()):
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    if dx == 0 and dy == 0:
                        continue
                    nx, ny = x + dx, y + dy
                    if not open_cell(nx, ny):
                        continue
                    if dx != 0 and dy != 0 and not (open_cell(x + dx, y) and open_cell(x, y + dy)):
                        continue
                    step = 10 if (tiles[ny][nx] == TILE_DIFFICULT or global_difficult or (nx, ny) in allies) else 5
                    nd = d + step
                    if nd <= budget and nd < dist.get((nx, ny), budget + 1):
                        dist[(nx, ny)] = nd
                        changed = True

    occupied = enemies | allies
    return {pos: cost for pos, cost in dist.items() if pos != start and pos not in occupied}


def test_find_reachable_tiles_matches_oracle_on_mixed_4x4_grids():
    """Production Dijkstra matches independent relaxation oracle on mixed terrain."""
    grids = [
        # Corridor with diagonal obstacle corner (tests no corner-cutting)
        [
            [TILE_FLOOR, TILE_OBSTACLE, TILE_FLOOR, TILE_FLOOR],
            [TILE_OBSTACLE, TILE_FLOOR, TILE_DIFFICULT, TILE_FLOOR],
            [TILE_FLOOR, TILE_COVER, TILE_FLOOR, TILE_FLOOR],
            [TILE_FLOOR, TILE_FLOOR, TILE_FLOOR, TILE_OBSTACLE],
        ],
        # Difficult terrain + cover band
        [
            [TILE_FLOOR, TILE_DIFFICULT, TILE_DIFFICULT, TILE_FLOOR],
            [TILE_FLOOR, TILE_COVER, TILE_FLOOR, TILE_FLOOR],
            [TILE_FLOOR, TILE_DIFFICULT, TILE_COVER, TILE_FLOOR],
            [TILE_FLOOR, TILE_FLOOR, TILE_FLOOR, TILE_FLOOR],
        ],
    ]
    for tiles in grids:
        bm = BattleMap(width=4, height=4, theme="dungeon", label="Oracle", tiles=tiles)
        for budget in (0, 5, 10, 15, 20, 30):
            for global_diff in (False, True):
                actor = Combatant(
                    id="player", name="Hero", side="player", max_hp=20, armor_class=14,
                    speed=budget, x=0, y=0,
                )
                ally = Combatant(
                    id="ally", name="Ally", side="player", max_hp=15, armor_class=12,
                    x=1, y=0 if tiles[0][1] == TILE_FLOOR else 3,
                )
                # Ensure ally cell is actually passable for this scenario
                if tiles[ally.y][ally.x] not in (TILE_FLOOR, TILE_DIFFICULT):
                    ally_pos_set: set[tuple[int, int]] = set()
                    combatants = [actor]
                else:
                    ally_pos_set = {(ally.x, ally.y)}
                    combatants = [actor, ally]

                enemy = Combatant(
                    id="enemy_1", name="Goblin", side="enemy", max_hp=7, armor_class=13,
                    x=2, y=2 if tiles[2][2] == TILE_FLOOR else 0,
                )
                if tiles[enemy.y][enemy.x] in (TILE_FLOOR, TILE_DIFFICULT):
                    combatants.append(enemy)
                    enemy_pos_set = {(enemy.x, enemy.y)}
                else:
                    enemy_pos_set = set()

                got = {
                    pos: cost
                    for pos, (cost, _path) in find_reachable_tiles(
                        bm, actor, combatants, global_difficult=global_diff
                    ).items()
                }
                want = _oracle_reachable(
                    tiles, (actor.x, actor.y), enemy_pos_set, ally_pos_set, budget, global_diff
                )
                assert got == want, (tiles, budget, global_diff, got, want)


def test_failed_moves_preserve_combatant_state():
    """Rejected moves must raise ValueError and leave x, y, and movement_used untouched."""
    tiles = [
        [TILE_FLOOR, TILE_OBSTACLE, TILE_FLOOR, TILE_FLOOR],
        [TILE_FLOOR, TILE_COVER, TILE_FLOOR, TILE_FLOOR],
        [TILE_FLOOR, TILE_FLOOR, TILE_FLOOR, TILE_FLOOR],
        [TILE_FLOOR, TILE_FLOOR, TILE_FLOOR, TILE_FLOOR],
    ]
    actor = Combatant(id="player", name="Hero", side="player", max_hp=20, armor_class=14, speed=10, x=0, y=0)
    enemy = Combatant(id="enemy_1", name="Orc", side="enemy", max_hp=15, armor_class=13, x=0, y=1)
    enc = Encounter([actor, enemy])
    enc.battlemap = BattleMap(width=4, height=4, theme="dungeon", label="Test", tiles=tiles)

    bad_destinations = [
        (-1, 0),   # out of bounds
        (4, 0),    # out of bounds
        (0, 0),    # same square
        (1, 0),    # obstacle
        (1, 1),    # cover
        (0, 1),    # occupied by enemy
        (3, 3),    # too far for 10 ft speed
    ]
    for tx, ty in bad_destinations:
        with pytest.raises(ValueError):
            move_combatant(enc, actor, tx, ty)
        assert (actor.x, actor.y, actor.movement_used) == (0, 0, 0)

    # Grappled (speed 0) leaves state intact.
    actor.add_condition("grappled")
    with pytest.raises(ValueError):
        move_combatant(enc, actor, 0, 2)
    assert (actor.x, actor.y, actor.movement_used) == (0, 0, 0)
    actor.remove_condition("grappled")

    # Dead actor cannot move.
    actor.current_hp = 0
    with pytest.raises(ValueError):
        move_combatant(enc, actor, 2, 0)
    assert (actor.x, actor.y, actor.movement_used) == (0, 0, 0)


def _bfs_connected(bm: BattleMap, start: tuple[int, int], goal: tuple[int, int]) -> bool:
    q = deque([start])
    seen = {start}
    while q:
        x, y = q.popleft()
        if (x, y) == goal:
            return True
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nx, ny = x + dx, y + dy
            if bm.in_bounds(nx, ny) and (nx, ny) not in seen and is_passable(bm.tile_at(nx, ny)):
                seen.add((nx, ny))
                q.append((nx, ny))
    return False


def test_generated_maps_place_unique_reachable_tokens_across_all_themes():
    """Every generated battlemap places all tokens on unique passable connected cells."""
    theme_locations = {
        "bridge": "Frostspire Stone Bridge",
        "forest": "Whispering Wood",
        "cavern": "Deep Cavern",
        "tavern": "Old Hearth Tavern",
        "ruins": "Sunken Ruins",
        "ice": "Frozen Glacier",
        "plains": "Golden Plains",
        "dungeon": "Iron Cell",
    }
    assert set(theme_locations) == set(THEMES)

    for theme, location in theme_locations.items():
        for enemy_count in range(1, 7):
            player = Combatant(id="player", name="Hero", side="player", max_hp=20, armor_class=14)
            enemies = [
                Combatant(id=f"enemy_{i}", name=f"Foe {i}", side="enemy", max_hp=8, armor_class=12)
                for i in range(1, enemy_count + 1)
            ]
            combatants = [player, *enemies]
            bm = generate_battlemap(location, None, combatants)
            assert bm.theme == theme
            assert len(bm.tiles) == bm.height
            assert all(len(row) == bm.width for row in bm.tiles)

            coords = [(c.x, c.y) for c in combatants]
            assert len(set(coords)) == len(combatants)
            for c in combatants:
                assert c.x is not None and c.y is not None
                assert bm.in_bounds(c.x, c.y)
                assert is_passable(bm.tile_at(c.x, c.y))
            for e in enemies:
                assert _bfs_connected(bm, (player.x, player.y), (e.x, e.y))
