# Measuring game turns

## Storage cost

Run `uv run python scripts/benchmark_story.py`. It appends a player and DM
entry (500 characters each) twelve times to two equivalent in-memory SQLite
saves, including commit, and checks that the final histories agree. These
local medians exclude prompts, disk sync, startup migration and inference.

| Initial entries | JSON rewrite | Indexed append |
| ---: | ---: | ---: |
| 100 | 0.382 ms | 0.282 ms |
| 10,000 | 38.454 ms | 1.561 ms |

## Live inference

Use a provider you intend to send synthetic game prompts to. Calls may incur
charges. This example targets the local OpenAI-compatible server.

```sh
LLM_PROVIDER=openai-compatible LLM_MODEL=muse-glimmer-1.5-30b \
LLM_BASE_URL=http://127.0.0.1:8000/v1 LLM_API_KEY=local OPENAI_API_KEY=local \
uv run python scripts/benchmark_turns.py --repeats 1 --output /tmp/turns.json
```

Each repeat creates a new game in a temporary SQLite database. DSPy caching
is disabled. The benchmark calls the streaming handler directly, consumes
its events and awaits background work before starting the next action.
Elapsed times begin before planning. First chunk is the first visible
narration event, commit is the saved turn's done event, and total includes
post-turn analysis. Browser rendering, network delivery to the browser,
voice and images are excluded.

The JSON report lists LiteLLM invocations and usage when the server reports
it. Retries inside a provider call are invisible. Tool accuracy compares
ordered function names against the scenario, including extra or missing
calls. Invalid calls fail registry validation. A failed event can be a
legitimate missed roll. State checks cover HP, healing, location, analysis
completion and the streamed HP delta. Continuity uses literal, case-insensitive
term matches. A synonym can miss this check and a contradiction can pass it.

## Local sample

One sequence on Muse Glimmer 1.5 30B. The potion turn overlapped a separate
warm-up run on the same server. Model output and dice vary. Repeat on an
idle server before comparing configurations.

| Action | First chunk | Commit | Total | Blocking / all calls | Input / output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Drink potion | 28.4 s | 36.2 s | 87.0 s | 1 / 2 | 2,571 / 4,019 |
| Recall password | 100.0 s | 102.9 s | 166.1 s | 2 / 3 | 3,710 / 6,342 |
| Roll stealth | 74.4 s | 81.5 s | 114.7 s | 2 / 3 | 4,162 / 5,006 |

The potion restored HP and the password was recalled as “marigold”.
Two of three function lists matched exactly. The stealth prompt explicitly
asked to roll. The planner proposed `request_check` instead of `roll_dice`.
That is a valid tool, but requesting a check and rolling it are different
outcomes. No invalid calls or state mismatches were recorded. All three
target terms appeared. An earlier password turn reached the first chunk in
53.8 seconds, illustrating how much latency varied across runs.
