---
name: test-and-suggest
description: "Playtests AutoDM live in a headless browser against the running backend and LLM across desktop and mobile, audits console/HTTP/server logs and state sync, and proposes 3-5 evidence-backed improvements without editing app code. Use when the user asks to playtest AutoDM, run test and suggest, QA gameplay loops, or find UX/rules bugs by playing."
---

# AutoDM Test and Suggest

Play through AutoDM like a real player, verify what the browser shows against backend state and logs, and propose 3-5 prioritized improvements.

## Scope

Playtest, investigate, and report only. Do **not** edit application source files until the user approves which suggestions to implement.

## 1. Start and verify the stack

1. Check whether the local LLM endpoint is up (e.g., `curl -sS http://127.0.0.1:8000/v1/models`) or inspect `.env` for the configured `LLM_*` values. For reasoning models, set `LLM_MAX_TOKENS=16384`.
2. Start the backend on a free port that does not collide with the LLM server (use `:8010` when `:8000` serves the LLM):
   ```sh
   HOST=127.0.0.1 PORT=8010 RELOAD=false LLM_PROVIDER=openai-compatible LLM_BASE_URL=http://127.0.0.1:8000/v1 LLM_MODEL=<model> LLM_API_KEY=local LLM_MAX_TOKENS=16384 uv run backend
   ```
3. Start the Vite dev server pointing at that backend:
   ```sh
   cd frontend && API_URL=http://127.0.0.1:8010 VITE_ALLOWED_HOSTS=true npx vite --host 127.0.0.1 --port 5173 --strictPort
   ```
4. Verify `curl -sS http://127.0.0.1:8010/health` returns healthy and `http://127.0.0.1:5173/` returns `200`. If the user is remote and wants to try the app, expose port `5173` with `bb connect expose 5173`.

## 2. Open headless browser and attach monitors

1. Open a session on the machine running the servers:
   ```sh
   bb browser-automation open --backend local --headless --machine <host-id> --json
   ```
   Copy the returned `previewDirective` once on its own line in your next visible message (do not wrap it in backticks or a code fence).
2. In DevBrowser scripts, access the tab via `const p = await browser.getPage("main")` and pass `{ waitUntil: "domcontentloaded", timeout: 30000 }` to `p.goto(...)` — `networkidle2` hangs on Vite's HMR WebSocket.
3. Attach page diagnostics immediately after loading:
   - `console.error` calls
   - `pageerror` / `window` `error` and `unhandledrejection` events
   - Non-2xx `fetch` responses (wrap `window.fetch` to record URL, method, and status)
4. Capture bounded screenshots inside scripts with `await p.shot({ type: "jpeg", maxEdge: 960, quality: 70 })` (or `bb browser-automation screenshot <session-id> --page main --json`) and inspect every screenshot with your image-reading tool.

## 3. Playtest matrix

Exercise untouched or recently changed flows rather than repeating only the happy path:

- **Setup:** `/` (saved games, orphaned saves), `/character/new` (custom wizard), and `/world/new` (starter hero recruiter, ready-made adventures).
- **Narrative turns (3-5+ turns):** Send varied actions and click AI suggestion chips; verify streaming, Markdown rendering, async suggestion updates, skill check prompts/persistence/continuation, and quest badge updates.
- **Tactical combat:** Trigger or enter an encounter; test BattleMap tile movement (`Move X/30 ft`), target selection, melee/ranged attacks, `Actions` drawer, casting a spell via chat and/or the `Spells` modal, `End Turn`, enemy turn resolution, and post-combat exit state.
- **Secondary workspaces & theme:** Check `Character & Gear`, `Quests`, and `Sheets` modals (`Spells`, `Inventory`, `Skills` roll, `Save / Load`, `Scene`, plus `Rest`/`World Map`/`Shop` out of combat). Toggle Dark and Light themes and check contrast and readability.
- **Responsive check:** Test both desktop (`1280x800`) and mobile (`390x844`, `isMobile: true, hasTouch: true`). Check `document.documentElement.scrollWidth <= window.innerWidth` on every key view and confirm bottom nav, battlemap tokens, buttons, and modals remain usable without overlap or clipping.

## 4. Cross-check server truth and logs

1. Read the backend daemon log tail for tracebacks, 4xx/5xx responses, skipped actions (e.g. `Skipping roll_initiative`), or orphaned save warnings.
2. Compare what the UI displays against the live API responses:
   - `GET /api/game/<id>/state`
   - `GET /api/game/<id>/combat/state`
   - `GET /api/characters/<id>/spells`
3. Watch for narration-vs-state drift (e.g., DM narrates casting a spell or dealing damage while spell slots or enemy HP did not change), inconsistent counters (e.g., round numbers or quest counts), and missing UI affordances.

## 5. Clean up and report

1. Close the browser session **after** reading all screenshots: `bb browser-automation close <session-id>` (closing deletes captured temp files). Leave the app servers running if the user is still testing.
2. Read the relevant source files to confirm exact root causes and file/line references for each finding — never guess at fixes.
3. Present 3-5 prioritized improvements. For each one, include:
   - **Symptom & evidence** (turn/screen/viewport, API output, screenshot or log observation)
   - **Root cause** (file path and line reference)
   - **Proposed fix** (small, concrete change)
4. Also summarize what was exercised, console/HTTP/backend log health, and any minor low-priority notes. Ask which suggestions to implement next.
