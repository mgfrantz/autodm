"""
Context Window Management — smart story summarization for efficient LLM context.

As the story log grows, old entries are summarized and condensed to keep the
context window manageable. The system maintains:
1. A summary of early game events
2. Recent raw entries for freshness
3. Structured summaries (NPCs, quests, locations) for fast retrieval

Summarization is mediated by DSPy (``StorySummaryModule``).
"""
import asyncio
import logging
import re
from dataclasses import dataclass, asdict, replace
from app.utils.time_utils import utcnow
from typing import Any, Optional

from app.llm.dspy_config import ensure_dspy_configured
from app.llm.dspy_modules import get_story_summary_module

logger = logging.getLogger(__name__)


@dataclass
class StorySummary:
    """Structured summary of story progress."""
    # Narrative summary
    summary: str  # Prose summary of key events
    
    # Structured data for quick reference
    npcs_met: list[str]  # Names and brief descriptions of NPCs encountered
    key_locations: list[str]  # Important places visited
    active_quests: list[str]  # Current quest objectives
    completed_quests: list[str]  # Finished quests
    current_act: int  # Story act number
    last_summarized_at: str  # ISO timestamp of last summary
    
    # Metadata
    entries_summarized: int  # How many story entries this summary covers
    summary_created_at: str  # When this summary was created
    
    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StorySummary":
        """Create from JSON-serializable dict.

        Tolerant of saved dicts missing fields (older saves) and of extra
        keys: unknown keys are ignored, missing ones take safe defaults.
        """
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        values = {k: v for k, v in (data or {}).items() if k in known}
        values.setdefault("summary", "")
        values.setdefault("npcs_met", [])
        values.setdefault("key_locations", [])
        values.setdefault("active_quests", [])
        values.setdefault("completed_quests", [])
        values.setdefault("current_act", 1)
        values.setdefault("last_summarized_at", "")
        values.setdefault("entries_summarized", 0)
        values.setdefault("summary_created_at", "")
        for key in ("npcs_met", "key_locations", "active_quests", "completed_quests"):
            if not isinstance(values.get(key), list):
                values[key] = []
        values["current_act"] = _coerce_act(values.get("current_act"), 1)
        values["entries_summarized"] = _coerce_act(values.get("entries_summarized"), 0)
        return cls(**values)


_STOPWORDS = {
    "a", "an", "the", "i", "you", "to", "of", "in", "on", "at", "by", "for",
    "with", "and", "or", "is", "are", "am", "do", "does", "did", "go", "goes",
    "look", "looking", "into", "about", "from", "my", "me", "we", "they",
    "that", "this", "it", "its", "as", "if", "then", "just", "now", "can",
    "will", "would", "should", "try", "trying", "want", "need", "please",
}


def _extract_keywords(text: str) -> list[str]:
    """Distinct lowercase content words from a player action (len >= 3)."""
    words = re.findall(r"[^\W_]{3,}", text.lower())
    return list(dict.fromkeys(w for w in words if w not in _STOPWORDS))[:16]


def _matches_keywords(text: str, keywords: list[str]) -> bool:
    if not keywords:
        return False
    lowered = text.lower()
    return any(word in lowered for word in keywords)


def _dedup_preserve(items: list[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if isinstance(item, str)))


def _coerce_act(value: Any, default: int) -> int:
    """Coerce an LLM-returned act value to an int, falling back on failure."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class ContextManager:
    """Manages story summarization and context building for LLM calls."""

    def __init__(
        self,
        summary_threshold: int = 20,  # Summarize after this many entries
        keep_raw_entries: int = 10,   # Keep this many recent entries un-summarized
        max_context_tokens: int = 3000,
        *,
        max_relevant_entries: int = 3,  # Relevant past events pulled into context
    ):
        self.summary_threshold = summary_threshold
        self.keep_raw_entries = keep_raw_entries
        self.max_context_tokens = max_context_tokens
        self.max_relevant_entries = max_relevant_entries

    def should_summarize(self, story_log: list[dict], summary: Optional[StorySummary]) -> bool:
        """Check if story log is long enough to trigger summarization.

        Counts entries since ``summary.entries_summarized``. A stale
        summary whose ``entries_summarized`` exceeds the current log length
        (e.g. after a restore) counts as covering nothing, so it retries.
        """
        if summary is None:
            return len(story_log) > self.summary_threshold
        covered = summary.entries_summarized if 0 <= summary.entries_summarized <= len(story_log) else 0
        return len(story_log) - covered >= self.summary_threshold

    async def summarize_story(
        self,
        story_log: list[dict],
        existing_summary: Optional[StorySummary] = None,
    ) -> StorySummary:
        """Rolling summary of ``story_log``, retaining a raw recent tail.

        Only entries up to ``len(story_log) - keep_raw_entries`` are
        summarized; the last ``keep_raw_entries`` stay raw and are still
        shown verbatim by :meth:`build_context`. If that cutoff would not
        advance past the previous summary, all unsummarized entries are
        summarized instead so progress is always made. Structured fields
        are merged over the previous summary, never dropped by an
        incremental prediction that omits them.

        On failure the previous summary is returned unchanged (callers may
        safely persist it); with no previous summary a ``RuntimeError``
        is raised so the caller does not persist an empty summary that
        would advance ``entries_summarized`` and hide unsummarized history.
        """
        total = len(story_log)
        start = 0
        base_summary = ""
        current_act = 1
        if existing_summary and existing_summary.entries_summarized > total:
            existing_summary = None
        if existing_summary is not None:
            start = min(max(existing_summary.entries_summarized, 0), total)
            base_summary = existing_summary.summary or ""
            current_act = existing_summary.current_act or 1
        cutoff = total - self.keep_raw_entries
        end = cutoff if cutoff > start else total
        entries_to_summarize = story_log[start:end]

        story_text = "\n\n".join(
            f"[{entry.get('role', 'unknown')}]: {entry.get('content', '')}"
            for entry in entries_to_summarize
        )
        if base_summary:
            story_text = f"PREVIOUS SUMMARY:\n{base_summary}\n\nNEW EVENTS:\n{story_text}"

        # DSPy call offloaded so the event loop is not blocked.
        try:
            ensure_dspy_configured()
            module = get_story_summary_module()
            result = await asyncio.to_thread(module.forward, story_entries=story_text)
        except Exception as exc:
            logger.error("Story summarization failed: %s", exc)
            if existing_summary is not None:
                return existing_summary
            raise RuntimeError("Story summarization failed") from exc

        new_text = getattr(result, "summary", "") or ""
        new_npcs = getattr(result, "npcs_met", None) or []
        new_locations = getattr(result, "key_locations", None) or []
        new_active = getattr(result, "active_quests", None) or []
        new_completed = getattr(result, "completed_quests", None) or []
        if not new_text and not (new_npcs or new_locations or new_active or new_completed):
            # Empty prediction (e.g. DSPy module swallowed its own error):
            # treat as failure, never advance entries_summarized.
            logger.error("Story summarization returned an empty result")
            if existing_summary is not None:
                return existing_summary
            raise RuntimeError("Story summarization returned an empty result")

        now = utcnow().isoformat()
        if existing_summary is not None:
            npcs = _dedup_preserve(list(existing_summary.npcs_met) + list(new_npcs))
            locations = _dedup_preserve(list(existing_summary.key_locations) + list(new_locations))
            active = _dedup_preserve(list(existing_summary.active_quests) + list(new_active))
            completed = _dedup_preserve(list(existing_summary.completed_quests) + list(new_completed))
        else:
            npcs, locations, active, completed = new_npcs, new_locations, new_active, new_completed
        return StorySummary(
            summary=new_text,
            npcs_met=npcs,
            key_locations=locations,
            active_quests=[quest for quest in active if quest not in completed],
            completed_quests=completed,
            current_act=_coerce_act(getattr(result, "current_act", None), current_act),
            last_summarized_at=now,
            entries_summarized=end,
            summary_created_at=now,
        )
    
    def saved_context(self, save, count, summary, action):
        """Retrieve a bounded window and translate the absolute summary cursor."""
        if summary and summary.entries_summarized > count:
            summary = None
        covered = summary.entries_summarized if summary else 0
        keep = max(self.keep_raw_entries, min(count - covered, self.summary_threshold))
        entries = save.prompt_entries(_extract_keywords(action), keep, self.max_relevant_entries * 8)
        if summary:
            summary = replace(summary, entries_summarized=max(0, covered - count + len(entries)))
        return self.build_context(entries, summary, max_recent_entries=keep, player_action=action)

    def build_context(
        self,
        story_log: list[dict],
        summary: Optional[StorySummary] = None,
        max_recent_entries: Optional[int] = None,
        player_action: Optional[str] = None,
        *,
        max_context_tokens: Optional[int] = None,
        max_relevant_entries: Optional[int] = None,
    ) -> str:
        """Build context combining summary, recent entries and relevant history.

        Live actions include unsummarized history between checkpoints and
        matching older events. Reserve space for the latest exchange first.
        """
        keep = self.keep_raw_entries if max_recent_entries is None else max(0, max_recent_entries)
        budget = self.max_context_tokens if max_context_tokens is None else max_context_tokens
        if budget <= 0:
            return ""
        if story_log and summary and summary.entries_summarized > len(story_log):
            summary = None
        relevant_limit = self.max_relevant_entries if max_relevant_entries is None else max_relevant_entries
        keywords = _extract_keywords(player_action) if player_action else []

        def format_entry(entry: dict) -> str:
            content = entry.get("content", "")
            # Center retrieved excerpts on the matched clue, including clues
            # beyond the old fixed 300-character cutoff.
            if player_action and len(content) > 600:
                lowered = content.lower()
                hit = next((lowered.index(k) for k in keywords if k in lowered), 0)
                start = max(0, hit - 200)
                content = content[start:start + 600]
            elif not player_action:
                content = content[:300]
            return f"[{entry.get('role', 'unknown')}]: {content}"

        def select(items: list[str]) -> list[str]:
            if not keywords:
                return items
            return [item for item in items if _matches_keywords(item, keywords)]

        summary_text = ""
        structured: list[tuple[str, list[str]]] = []
        if summary is not None:
            summary_text = summary.summary or ""
            structured = [
                ("NPCs Met", select(list(summary.npcs_met or []))),
                ("Locations Visited", select(list(summary.key_locations or []))),
                ("Active Quests", select(list(summary.active_quests or []))),
                ("Completed Quests", select(list(summary.completed_quests or []))),
            ]

        # Between checkpoints, keep the unsummarized interval in the
        # live turn prompt too. The token budget still bounds this interval.
        if player_action and max_recent_entries is None:
            covered = summary.entries_summarized if summary else 0
            keep = max(keep, min(len(story_log) - covered, self.summary_threshold))
        recent: list[dict] = list(story_log[-keep:]) if keep and story_log else []
        past: list[tuple[int, int, dict]] = []  # (score, index, entry), pre-recent only
        if keywords and relevant_limit > 0 and len(story_log) > keep:
            for idx, entry in enumerate(story_log[: len(story_log) - keep] if keep else story_log):
                lowered = entry.get("content", "").lower()
                score = sum(1 for word in keywords if word in lowered)
                if score:
                    past.append((score, idx, entry))
            past.sort(key=lambda item: (-item[0], -item[1]))
            past = past[:relevant_limit]
            past.sort(key=lambda item: item[1])  # chronological display

        def render(recent_entries: list[dict], past_entries: list[dict], prose: str,
                   sections: list[tuple[str, list[str]]]) -> str:
            parts: list[str] = []
            if summary is not None:
                parts.append(f"STORY SO FAR:\n{prose}")
                for label, items in sections:
                    if items:
                        parts.append(f"\n{label}: {', '.join(items)}")
            if recent_entries:
                parts.append("\n\nRECENT EVENTS:")
                parts.extend(format_entry(entry) for entry in recent_entries)
            if past_entries:
                parts.append("\n\nRELEVANT PAST EVENTS:")
                parts.extend(format_entry(entry) for entry in past_entries)
            return "\n".join(parts)

        recent_entries = list(recent)
        past_entries = [entry for _, _, entry in past]
        prose = summary_text
        sections = list(structured)
        # Keep the newest exchange ahead of lengthy summary prose.
        limit = budget * 4
        def current():
            return render(recent_entries, past_entries, prose, sections)

        while len(current()) > limit and len(recent_entries) > 2:
            recent_entries.pop(0)
        if len(current()) > limit:
            prose = prose[:max(0, limit - len(render(recent_entries, past_entries, "", sections)))]
        while len(current()) > limit and sections:
            sections.pop()
        while len(current()) > limit and past_entries:
            past_entries.pop(0)
        return current()[-limit:]

    def get_estimated_tokens(self, text: str) -> int:
        """Rough estimate of token count (4 chars ≈ 1 token).
        
        Args:
            text: Text to estimate
        
        Returns:
            Estimated token count
        """
        return len(text) // 4


# Default singleton
_default_manager = ContextManager()


def get_context_manager() -> ContextManager:
    """Get the default context manager singleton."""
    return _default_manager