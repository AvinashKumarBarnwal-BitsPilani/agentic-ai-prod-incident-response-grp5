"""Checks the scoring rules of the evaluation harness."""
from contracts.schemas import Citation, Evidence, Hypothesis, ProposedFix, VerificationResult
from eval.run_eval import Judgement, score, summary

TRUTH = {"incident_id": "INC-06", "root_cause": "x", "root_cause_keywords": ["feature flag", "config"],
         "expected_branch": "deploy", "key_evidence": ["deploy:s:dep-1"],
         "expected_fix": {"action": "rollback", "to_version": "1.0.0"}}


def state(cause="A feature-flag Config was wrong", supported=True, cited="deploy:s:dep-1"):
    citations = [Citation(source_id=cited, quote="q")]
    return {"hypothesis": Hypothesis(root_cause=cause, incident_type="config", confidence=0.9,
                                     supporting_evidence=[], citations=citations),
            "verification": VerificationResult(supported=supported, reason="r"),
            "evidence": [Evidence(evidence_id="ev-001", source_type="deploy", source_id="deploy:s:dep-1", content="c")],
            "proposed_fix": ProposedFix(action="rollback", params={"to_version": "1.0.0"}, summary="s",
                                        risk="low", citations=citations),
            "branch": "deploy", "status": "resolved"}


def test_correct_answer():
    result = score(state(), TRUTH, 5)
    assert result["correct"] and result["fix_ok"] and result["branch_ok"] and result["key_evidence_cited"]


def test_wrong_answers():
    assert not score(state(cause="A config was wrong"), TRUTH, 5)["correct"]
    assert not score(state(supported=False), TRUTH, 5)["correct"]
    assert not score(state(cited="deploy:s:made-up"), TRUTH, 5)["correct"]
    assert not score({}, TRUTH, 5)["correct"]


def test_any_one_alternative_keyword_is_enough():
    truth = {**TRUTH, "root_cause_keywords": [["query", "statement", "INSERT"], "lock"]}
    job = "Batch job archive_reports ran INSERT INTO report_archive SELECT * FROM report_runs, holding locks"
    assert score(state(cause=job), truth, 5)["correct"]
    symptom = score(state(cause="Lock contention in reporting-service"), truth, 5)
    assert not symptom["correct"] and symptom["missing_keywords"] == ["query / statement / INSERT"]
    assert not score(state(cause="A slow query"), truth, 5)["correct"]


def test_summary_reports_a_missed_target(monkeypatch):
    monkeypatch.setattr("eval.run_eval.stubs", ())
    text = summary([{**score({}, TRUTH, 200), "error": "boom"}])
    assert "0 of 1" in text and "boom" in text and "**Target met:** **no**" in text


def test_judge_replaces_keywords_but_not_the_other_rules():
    yes, no = Judgement(same_cause=True, reason="r"), Judgement(same_cause=False, reason="r")
    reworded = score(state(cause="A bad setting"), TRUTH, 5, yes)
    assert reworded["correct"] and not reworded["keywords_ok"]
    assert not score(state(), TRUTH, 5, no)["correct"]
    assert not score(state(cited="deploy:s:made-up"), TRUTH, 5, yes)["correct"]
