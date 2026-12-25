# DnD LLM Game — Design Document

## Vision

A browser-based single-player DnD game where an LLM acts as the Dungeon Master. The LLM generates complete worlds, campaigns, and encounters, then guides the player through them with dynamic narration, combat, and decision-making — all tailored to the player's character.

## Core Pillars

1. **LLM as DM** — The LLM narrates, reacts, adjudicates, and improvises. It runs the world.
2. **Procedural Worlds** — Each new game generates a unique world: regions, settlements, factions, dungeons, and a campaign arc.
3. **Character-Driven** — Full DnD character creation. Campaigns scale and adapt to class, level, and abilities.
4. **Browser-Native** — Runs entirely in the browser. No downloads. React frontend + backend API.

## Architecture

### Frontend (React + Vite + TypeScript)
- **Slate Chronicle Design System**: Editorial folio aesthetic with dual Light/Dark themes via CSS custom properties, self-hosted three-voice typography (**Cormorant Garamond**, **Lato**, **Red Hat Mono**), sharp 4px ledger geometry, and dark-inset inline event cards
- Character creation wizard (4 steps over preserved hero form)
- World map / region navigation view
- Tabbed gameplay workspace (`GameView`):
  - **Chronicle**: Collapsible **Tactical Battlemap** (5-ft square grid in combat) or cached scene illustration, editorial narration feed, quick Dice Tray, and docked action composer
  - **Character & Gear**: Unified sheet ledger (clickable ability scores, saving throws, skills, attacks, and inventory)
  - **Quests**: Campaign quest log paired with world memory and local session notes
- Secondary rule/media panels via the grouped **Sheets** tools drawer
- Combat tracker (initiative, HP, dice rolls, abilities)
- Decision/choice interface

### Tactical Combat Battlemap
- Pure grid engine (`backend/app/engine/battlemap.py`) providing 5-ft square grids (`12×8`), terrain types (`floor`, `difficult`, `cover`, `obstacle`), Chebyshev 5e distance, 8-way Dijkstra movement without diagonal corner-cutting, half-cover (+2 AC vs ranged), opportunity-attack warnings, and `shove(option="push")` displacement
- REST endpoints: `POST /api/game/{game_id}/combat/move`, `POST /api/game/{game_id}/combat/enemy-turn`, plus opt-in `enforce_range` on `POST /api/game/{game_id}/combat/attack`
- Deterministic themed layouts (`bridge`, `forest`, `cavern`, `tavern`, `ruins`, `ice`, `plains`, `dungeon`) persisted in `game_state["combat"]["battlemap"]` and verified with Z3 metric/budget proofs and an independent bounded grid oracle

### Backend (Python — FastAPI)
- **Game Engine** — Manages game state, rules adjudication, dice mechanics
- **LLM Orchestrator** — Manages prompts, context windows, and DM responses
- **World Generator** — Uses LLM to generate worlds, regions, NPCs, quest arcs
- **Campaign Manager** — Tracks story state, quest progress, encounters
- **Persistence** — SQLite for game saves, character data, world state

### LLM Integration
- Provider-agnostic (OpenAI / Claude / local model via config)
- Structured outputs for game data (JSON schemas)
- Context management: maintains session history + world state + character state
- Prompt engineering for DM persona, tone, and rule adherence

### Streamed player turns

A streamed turn waits for one model call when an exact command resolves locally, or two when it needs the DSPy planner. These counts exclude retries and unfinished analysis from the previous turn.

1. Join any unfinished analysis for this save. Build bounded campaign context from the rolling summary, recent entries and relevant history.
2. Route unambiguous commands against the current character and encounter. Send ambiguous actions to the structured planner. Validate both sources against the tool registry before running the engine. Store the mechanical actions and results alongside the DM story entry.
3. Stream narration based on resolved outcomes. Commit the story, mechanical state, character changes and pending analysis ID together. A conflicting write or empty narration produces an SSE error. The terminal event carries committed story entries, combat state, character changes and game state for a single Zustand update.
4. After the response, analyze quests, NPC reactions, flags and suggestions and roll the summary forward when needed. The browser requests the result at `POST /api/game/{game_id}/turns/{turn_id}/updates` without blocking input. It discards stale results. A worker-local lock joins concurrent requests. A conditional database write prevents duplicate application across workers. A pending marker allows the next request to resume interrupted work.

The streamed path releases database sessions during inference. Timing logs measure planning, first chunk and time to mechanical commit. The non-streaming action endpoint still returns suggestions inline.

## Game Flow

```
1. New Game → Choose: Generate New World (or load save)
2. Character Creation:
   - Race, Class, Background
   - Ability scores (point buy or roll)
   - Equipment, spells (if applicable)
   - Backstory hooks
3. World Generation (LLM creates):
   - World overview (setting, tone, major conflicts)
   - Starting region + settlement
   - Campaign arc (3-5 acts with escalating stakes)
   - Key NPCs, factions, and hooks
4. Gameplay Loop:
   - DM narrates scene → Player chooses action → DM resolves
   - Exploration, social, combat encounters
   - Level progression, loot, story advancement
   - World reacts to player choices
```

## Tech Stack

| Layer | Choice | Why |
|-------|--------|-----|
| Frontend | React 18 + Vite + TypeScript | Fast, type-safe, huge ecosystem |
| Styling | TailwindCSS | Rapid UI, consistent theming |
| State | Zustand | Lightweight, no boilerplate |
| Backend | FastAPI (Python) | Async, fast, LLM-friendly ecosystem |
| Database | SQLite (start) → PostgreSQL (scale) | Zero-config to start |
| LLM | Provider-agnostic via config | Flexibility |

## DnD Rules Coverage (MVP)

- Character: Race, Class (core 12), Background, Abilities
- Mechanics: d20 rolls, advantage/disadvantage, skill checks
- Combat: Initiative, attacks, damage, conditions
- Magic: Spell slots, cantrips (simplified per class)
- Progression: XP, leveling (1-20)
- Equipment: Weapons, armor, consumables

## MVP Scope (First Playable)

1. ✅ Character creation (race, class, abilities)
2. ✅ World generation (single region + 1 quest arc)
3. ✅ DM narration with choice responses
4. ✅ Basic combat (attack, damage, HP)
5. ✅ Dice rolling (d20 system)
6. ✅ Save/load game

## Future (Post-MVP)
- Multiplayer (party-based)
- Visual map rendering
- AI-generated images for scenes/NPCs (in flight)
- Voice narration (TTS DM) (in flight)
- Homebrew content support
- Advanced rules (multiclassing, feats)

## Project Structure

```
dnd-llm-game/
├── frontend/          # React app
│   ├── src/
│   │   ├── components/
│   │   ├── views/
│   │   ├── stores/
│   │   └── types/
├── backend/           # FastAPI server
│   ├── app/
│   │   ├── api/       # API routes
│   │   ├── engine/    # Game logic & rules
│   │   ├── llm/       # LLM orchestration
│   │   ├── models/    # DB models
│   │   └── prompts/   # DM prompt templates
│   └── data/          # SQLite, world data
├── DESIGN.md
└── AGENTS.md
```

## Story persistence and replay

Each game appends its events to `story_entries`, indexed by game and entry ID.
The original JSON payload preserves timestamps, tool arguments, and results.
Role and content are separate projections for prompt and media queries.
Streaming writes both entries in the same transaction as the conditional
character and game updates. Periodic summaries fetch text through the
committed turn boundary. Ordinary prompts fetch a recent window and up to
eight older candidates per relevant slot. Substring matching can still scan
older text within the game.

Startup migrates legacy arrays transactionally and retains malformed data
for repair. Back up SQLite before upgrading. Older application versions
cannot read migrated history. Full state and save slots retain the JSON
array format. Restoring a slot replaces its entries, so restart pagination
after a restore. Use `GET /api/game/{game_id}/story?after=0&limit=50`
and pass the returned `next_cursor` as `after` until it is null.
