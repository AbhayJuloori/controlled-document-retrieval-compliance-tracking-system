from scripts.evaluate import regressions

BASE = {"questions": 60, "tolerance": 0.02,
        "metrics": {"citation_accuracy": 1.0, "stale_version_citation_rate": 0.0, "grounding_rate": 0.5875}}


def test_unchanged_metrics_pass():
    assert regressions({"questions": 60, **BASE["metrics"]}, BASE) == []


def test_drops_and_stale_citations_fail():
    fails = regressions({"questions": 60, "citation_accuracy": 0.95, "stale_version_citation_rate": 0.05,
                         "grounding_rate": 0.58}, BASE)
    assert [f.split(":")[0] for f in fails] == ["citation_accuracy", "stale_version_citation_rate"]


def test_missing_metric_or_changed_question_count_fails():
    fails = regressions({"questions": 59, "citation_accuracy": 1.0, "stale_version_citation_rate": 0.0}, BASE)
    assert "grounding_rate: missing" in fails and any(f.startswith("questions") for f in fails)
