"""Recoverable, versioned post-processing for committed player turns."""
import asyncio
import json
import logging
from weakref import WeakValueDictionary

from app.engine.context import StorySummary
from app.models.models import GameSave

logger = logging.getLogger(__name__)
_locks = WeakValueDictionary()


async def complete_turn(game_id, session_factory, analyze, context, turn_id=None):
    """Join an in-flight analysis or resume it after a disconnect/restart.

    The lock avoids duplicate inference within a worker. The conditional write
    protects against other workers, save restores and unrelated state changes.
    """
    lock = _locks.setdefault(game_id, asyncio.Lock())
    async with lock:
        for _ in range(3):
            with session_factory() as db:
                save = db.get(GameSave, game_id)
                if save is None:
                    return None
                state = json.loads(save.game_state)
                turn = state.get("_turn")
                if not turn or (turn_id and turn["id"] != turn_id):
                    return None
                if not turn.get("pending"):
                    return _result(state, save.current_act)
                turn_id = turn["id"]
                version = save.updated_at
                end = turn["end"]
                narration = save.story_text(end=end, start=end - 1)[0]["content"]
                summary_data = json.loads(save.story_summary or "null")
                act = save.current_act

            summary = StorySummary.from_dict(summary_data) if summary_data else None
            state, suggestions = await analyze(narration, state)
            changes = {}
            if context.should_summarize(range(end), summary):
                with session_factory() as db:
                    log = db.get(GameSave, game_id).story_text(end=end)
                try:
                    updated = await context.summarize_story(log, summary)
                    if updated and updated.summary:
                        changes["story_summary"] = json.dumps(updated.to_dict())
                        act = updated.current_act or act
                        changes["current_act"] = act
                except Exception:
                    logger.exception("Could not summarize game %s", game_id)
            state["_turn"] = {"id": turn_id, "suggestions": suggestions}
            changes["game_state"] = json.dumps(state)
            with session_factory() as db:
                if db.query(GameSave).filter_by(id=game_id, updated_at=version).update(
                    changes, synchronize_session=False
                ):
                    db.commit()
                    return _result(state, act)
        raise RuntimeError("Game changed repeatedly during turn completion")


def _result(state, act):
    return {
        "turn_id": state["_turn"]["id"],
        "action_suggestions": state["_turn"]["suggestions"],
        "current_act": act,
        "updates": {k: state[k] for k in ("quest_log", "world_state", "active_quests") if k in state},
    }
