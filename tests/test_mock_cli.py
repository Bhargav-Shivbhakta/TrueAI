import json

from mock_interview.cli import main


def test_fake_run_prints_a_debrief(capsys):
    assert main(["run", "--area", "software", "--minutes", "15", "--fake"]) == 0
    out = capsys.readouterr().out
    assert "Debrief (completed" in out and "Stronger answer" in out and out.count("\nQ") >= 4


def test_json_output_is_valid_and_has_transcript(capsys):
    assert main(["run", "--area", "data", "--fake", "--json", "--round", "mixed", "--persona", "marcus"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["transcript"][0]["speaker"] == "interviewer" and "AI interviewer" in d["transcript"][0]["text"]
    assert d["plan"]["round_type"] == "mixed" and d["cost"]["total_usd"] < 1.0


def test_verbose_prints_captions(capsys):
    main(["run", "--area", "software", "--fake", "--verbose"])
    assert "caption:" in capsys.readouterr().out


def test_without_fake_explains_what_is_missing(capsys):
    assert main(["run", "--area", "software"]) == 2
    assert "--fake" in capsys.readouterr().err


def test_bad_area_and_too_long_free_session_are_plain_errors(capsys):
    assert main(["run", "--area", "nope", "--fake"]) == 2
    assert "Unknown job area" in capsys.readouterr().err
    assert main(["run", "--area", "software", "--minutes", "30", "--fake"]) == 2
    assert "15 minutes" in capsys.readouterr().err


def test_a_crashed_session_gives_the_free_session_back(capsys, monkeypatch):
    import mock_interview.cli as cli
    import mock_interview.quota as quota

    stores = []
    real_store = quota.InMemoryQuotaStore

    def spy(**kw):
        stores.append(real_store(**kw))
        return stores[-1]

    def boom(self):
        raise RuntimeError("audio device lost")

    monkeypatch.setattr(cli, "InMemoryQuotaStore", spy)
    monkeypatch.setattr(cli.Interviewer, "run", boom)
    assert main(["run", "--area", "software", "--fake"]) == 1
    assert "free session was not used" in capsys.readouterr().err
    assert not stores[0].free_session_used("demo-account")
