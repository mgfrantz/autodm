"""Player-facing memory continuity across summary boundaries."""
from app.engine.context import ContextManager, StorySummary


def test_action_keeps_unsummarized_entries_between_checkpoints():
    manager = ContextManager()
    log = [{"role": "dm", "content": f"Detail [{i}]"} for i in range(19)]
    prompt = manager.build_context(log, player_action="Continue walking")
    assert all(entry["content"] in prompt for entry in log)
    summary = StorySummary.from_dict({"summary": "Arrived", "entries_summarized": 4})
    prompt = manager.build_context(log, summary, player_action="Continue walking")
    assert all(entry["content"] in prompt for entry in log[4:])


def test_oversized_summary_does_not_displace_latest_turn():
    manager = ContextManager(max_context_tokens=80)
    summary = StorySummary.from_dict({"summary": "ancient " * 400, "entries_summarized": 1})
    log = [{"role": "dm", "content": "Old"}, {"role": "dm", "content": "The bridge falls."}]
    prompt = manager.build_context(log, summary, player_action="Cross the river")
    assert "The bridge falls" in prompt
    assert manager.get_estimated_tokens(prompt) <= 80
