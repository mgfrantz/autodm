"""Pure benchmark scoring for a single turn. No I/O, no model calls.

Transparent proxies only: positional tool-selection accuracy, counts
of invalid actions and failed events, state subset-match, and
case-insensitive continuity-term recall in the narration.
"""

from typing import Any

from app.engine.action_registry import validate_actions

_MISSING = object()


def score_turn(
    actions: list[dict],
    events: list[dict],
    narration: str,
    *,
    expected_functions: list[str],
    continuity_terms: list[str],
    expected_state: dict[str, Any],
    actual_state: dict[str, Any],
) -> dict[str, Any]:
    actual_functions = [
        action.get("function") if isinstance(action, dict) else None
        for action in actions
    ]
    validated = validate_actions(actions)
    # Validate individually so the production batch cap can't hide bad calls.
    invalid_tool_count = sum(not validate_actions([action]) for action in actions)
    failed_event_count = sum(
        1
        for event in events
        if isinstance(event, dict)
        and (
            event.get("success") is False
            or (
                isinstance(event.get("data"), dict)
                and event["data"].get("success") is False
            )
        )
    )
    denominator = max(len(expected_functions), len(actual_functions))
    tool_selection_accuracy = (
        sum(
            expected == actual
            for expected, actual in zip(expected_functions, actual_functions)
        )
        / denominator
        if denominator
        else 1.0
    )
    state_mismatches = [
        key
        for key, value in expected_state.items()
        if actual_state.get(key, _MISSING) != value
    ]
    lowered = (narration or "").lower()
    matched_terms, missing_terms = [], []
    for term in continuity_terms:
        (matched_terms if term and term.lower() in lowered else missing_terms).append(
            term
        )
    return {
        "tool_selection_accuracy": tool_selection_accuracy,
        "tool_selection_exact_match": actual_functions == list(expected_functions),
        "actual_functions": actual_functions,
        "valid_tool_count": len(validated),
        "invalid_tool_count": invalid_tool_count,
        "event_count": len(events),
        "failed_event_count": failed_event_count,
        "state_consistency": (
            (len(expected_state) - len(state_mismatches)) / len(expected_state)
            if expected_state
            else 1.0
        ),
        "state_mismatches": state_mismatches,
        "continuity_term_recall": (
            len(matched_terms) / len(continuity_terms) if continuity_terms else 1.0
        ),
        "matched_continuity_terms": matched_terms,
        "missing_continuity_terms": missing_terms,
    }
