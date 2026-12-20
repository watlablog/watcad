from watcad.ai.usage import UsageTracker


def test_token_breakdowns_are_not_added_to_totals():
    tracker = UsageTracker()
    data = {"model": "actual", "usage": {"input_tokens": 63, "output_tokens": 40,
            "input_tokens_details": {"cached_tokens": 51},
            "output_tokens_details": {"reasoning_tokens": 20}, "total_tokens": 103}}
    stats = tracker.record(data, 1.5)
    assert (stats.model, stats.seconds) == ("actual", 1.5)
    assert (stats.input, stats.cached, stats.output, stats.reasoning) == (63, 51, 40, 20)
    assert stats.total == tracker.total == 103
    tracker.record(data, 2)
    assert tracker.total == 206 and tracker.missing == 0


def test_missing_usage_in_streams_remains_unknown():
    tracker = UsageTracker()
    for usage in (None, {}, {"usage": {"total_tokens": -1}}, {"usage": {"total_tokens": True}}):
        stats = tracker.record(usage, .1)
        assert stats.total is stats.cached is stats.reasoning is None
    assert tracker.total == 0 and tracker.missing == 4
    zero = tracker.record({"usage": {"total_tokens": 0}}, .2)
    assert zero.total == 0 and tracker.missing == 4
