from tenderwatch.cli import build_parser, main, query_from_args


def test_cli_stats_and_sources(tmp_path, capsys):
    db = str(tmp_path / "t.db")
    assert main(["--db", db, "sources"]) == 0
    assert "gosplan" in capsys.readouterr().out
    assert main(["--db", db, "stats"]) == 0
    assert '"total": 0' in capsys.readouterr().out


def test_cli_query_from_args():
    parser = build_parser()
    args = parser.parse_args(
        ["search", "--text", "ремонт -кровли", "--region", "39", "--price-max", "1000000", "--law", "44"]
    )
    query = query_from_args(args)
    assert query.regions == frozenset({39})
    assert query.laws == frozenset({"44"})
    assert str(query.price_max) == "1000000"
    assert query.text.excluded == ("кровли",)
