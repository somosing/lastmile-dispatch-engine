from dispatch_engine.scenarios import baskets, experiment


def test_reproducible_paired_days(tmp_path, monkeypatch):
    monkeypatch.setenv("DEPOT_ROUTING", "approximate")
    assert baskets(42) == baskets(42)
    assert any(o["pfand_cents"] for o in baskets(42))
    path = tmp_path / "orders.jsonl"
    result = experiment(2, 30, 42, path)
    assert len(path.read_text().splitlines()) == 60
    assert len(result["results"]) == 4
    for row in result["results"]:
        assert row["scheduled"] + row["unassigned"] + row["rejected"] == 60
        assert sum(row["scheduled_by_day"]) == row["scheduled"]
