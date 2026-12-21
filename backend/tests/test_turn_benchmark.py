import asyncio

from sqlalchemy.orm import sessionmaker

from scripts.benchmark_turns import measure, seed


def test_measure_persists_and_scores_potion_with_mock_provider(db_session):
    factory = sessionmaker(bind=db_session.get_bind())
    game_id = seed(factory)
    result = asyncio.run(
        measure(factory, game_id, "Drink the healing potion", ["use_item"], [])
    )
    assert result["first_chunk_ms"] <= result["commit_ms"] <= result["total_ms"]
    assert result["calls"] == []
    assert result["scores"]["tool_selection_exact_match"]
    assert result["scores"]["state_mismatches"] == []
    assert result["committed_hp_matches"]
