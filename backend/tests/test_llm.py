"""LLM layer with the API mocked: PII masking, cache, structured output, skipping without a key."""

import json
from datetime import date
from types import SimpleNamespace

import polars as pl
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy import select

from app.core.config import get_settings
from app.models import Case, CaseExplanation, Dataset, Job
from app.services.llm import client, explain, merchants
from app.services.llm.pii import Masker, token


@pytest.fixture
def api_key(monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", SecretStr("test-key"))


@pytest.fixture
def calls(monkeypatch):
    """Replaces the API: records every payload, answers each case with its own facts."""
    sent = []

    def fake_ask(system, facts, output, max_tokens=8000):
        sent.append(json.dumps(facts, default=str))
        if output is explain.Explanations:
            return explain.Explanations(
                explanations=[
                    explain.Explanation(
                        case_ref=case["case_ref"],
                        title=f"Potential anomaly: {case['pattern']}",
                        explanation=f"{case['entity']} has {case['transactions_in_case']} "
                        "unusual transactions.",
                        why_flagged=[f"exposure {case['exposure']}"],
                        possible_innocent_reasons=["a legitimate correction"],
                        suggested_next_step="Pull the invoices.",
                        confidence="high",
                    )
                    for case in facts["cases"]
                ]
            )
        return output(merchants=[{"merchant": m, "category": "meals"} for m in facts["merchants"]])

    monkeypatch.setattr(client, "ask", fake_ask)
    return sent


# -- masking ---------------------------------------------------------------


def test_masker_swaps_names_and_ids_for_stable_tokens_and_back():
    masker = Masker([("EMP", "EMP-0014", "Ann Lee"), ("VEN", "VEN-0102", "Apex LLC")])
    ann, apex = token("EMP", "EMP-0014"), token("VEN", "VEN-0102")
    text = "ANN LEE paid Apex LLC; EMP-0014 approved it. Annex and Annual are not names."
    masked = masker.mask({"note": text, "ids": ["VEN-0102"], "amount": 12.5})
    assert (
        masked["note"] == f"{ann} paid {apex}; {ann} approved it. Annex and Annual are not names."
    )
    assert masked["ids"] == [apex] and masked["amount"] == 12.5
    assert masker.unmask(masked["note"]).startswith("Ann Lee paid Apex LLC; Ann Lee approved")
    assert token("EMP", "EMP-0014") == ann  # stable, so cache keys stay stable


# -- structured output --------------------------------------------------------


def test_explanation_schema_rejects_missing_fields_and_unknown_confidence():
    good = {
        "case_ref": "C1",
        "title": "t",
        "explanation": "e",
        "why_flagged": ["w"],
        "possible_innocent_reasons": ["p"],
        "suggested_next_step": "s",
        "confidence": "medium",
    }
    assert explain.Explanation.model_validate(good).confidence == "medium"
    with pytest.raises(ValidationError):
        explain.Explanation.model_validate(good | {"confidence": "certain"})
    with pytest.raises(ValidationError):
        explain.Explanation.model_validate({k: v for k, v in good.items() if k != "why_flagged"})
    with pytest.raises(ValidationError):
        explain.Explanation.model_validate(good | {"fraud": True})  # no extra fields


def test_client_turns_refusals_and_cut_offs_into_errors(api_key, monkeypatch):
    usage = SimpleNamespace(input_tokens=10, output_tokens=5, cache_read_input_tokens=0)

    def fake_client(stop_reason, parsed):
        response = SimpleNamespace(
            stop_reason=stop_reason, parsed_output=parsed, usage=usage, _request_id="req_1"
        )
        parse = lambda **kwargs: response  # noqa: E731
        return SimpleNamespace(messages=SimpleNamespace(parse=parse))

    monkeypatch.setattr(client, "_client", lambda: fake_client("end_turn", "ok"))
    assert client.ask("s", {}, explain.Explanations) == "ok"
    for stop in ("refusal", "max_tokens"):
        monkeypatch.setattr(client, "_client", lambda stop=stop: fake_client(stop, None))
        with pytest.raises(client.LLMError):
            client.ask("s", {}, explain.Explanations)


def test_claude_wins_when_both_keys_are_set_else_gemini(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "gemini_api_key", None)
    assert client.provider() is None and not client.available()
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("g"))
    assert client.provider() == "gemini"
    monkeypatch.setattr(settings, "anthropic_api_key", SecretStr("a"))
    assert client.provider() == "claude"


def test_gemini_answers_are_validated_and_failures_become_errors(monkeypatch):
    from google.genai import errors as genai_errors

    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    monkeypatch.setattr(get_settings(), "gemini_api_key", SecretStr("g"))
    usage = SimpleNamespace(
        prompt_token_count=10, candidates_token_count=5, cached_content_token_count=None
    )
    good = '{"explanations": []}'
    sent = {}

    def fake_gemini(finish, text, error=None):
        def generate_content(**kwargs):
            sent.update(kwargs)
            if error:
                raise error
            candidate = SimpleNamespace(finish_reason=SimpleNamespace(name=finish))
            return SimpleNamespace(candidates=[candidate], text=text, usage_metadata=usage)

        return SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))

    monkeypatch.setattr(client, "_gemini", lambda: fake_gemini("STOP", good))
    assert client.ask("system", {"a": 1}, explain.Explanations) == explain.Explanations(
        explanations=[]
    )
    schema = sent["config"].response_json_schema
    assert schema == explain.Explanations.model_json_schema()
    assert sent["config"].system_instruction == "system" and sent["contents"] == '{"a": 1}'
    assert sent["config"].thinking_config.thinking_level == "LOW"

    for finish, text, error, message in (
        ("SAFETY", None, None, "declined"),
        ("MAX_TOKENS", None, None, "cut off"),
        ("MAX_TOKENS", '{"explan', None, "cut off"),
        ("STOP", '{"not": "validated"}', None, "expected format"),
        (None, None, genai_errors.APIError(429, {}), "rate limited"),
        (
            None,
            None,
            genai_errors.APIError(429, {"error": {"details": "GenerateRequestsPerDay"}}),
            "daily quota",
        ),
        (None, None, genai_errors.APIError(403, {}), "key was rejected"),
        (None, None, genai_errors.APIError(503, {}), "overloaded right now"),
    ):
        monkeypatch.setattr(
            client, "_gemini", lambda f=finish, t=text, e=error: fake_gemini(f, t, e)
        )
        with pytest.raises(client.LLMError, match=message):
            client.ask("s", {}, explain.Explanations)


# -- explanations on the synthetic company ---------------------------------------


def test_explanations_are_cached_and_never_carry_real_names(db, analysed, api_key, calls):
    first = explain.explain(db, analysed, top_n=12)
    assert first["explained"] == 12 and first["cached"] == 0
    assert 0 < first["calls"] <= 12  # similar cases share a call

    names = set()
    folder = analysed.parquet_path
    for file, columns in (
        ("employees.parquet", ["name", "employee_id"]),
        ("vendors.parquet", ["name", "vendor_id"]),
    ):
        frame = pl.read_parquet(f"{folder}/{file}", columns=columns)
        names |= {v for c in columns for v in frame[c].drop_nulls().to_list()}
    payload = "\n".join(calls)
    leaked = sorted(n for n in names if n.lower() in payload.lower())
    assert leaked == [], leaked[:5]
    assert "VEN_" in payload or "EMP_" in payload

    stored = db.scalars(select(CaseExplanation)).all()
    assert len(stored) == 12
    shown = " ".join(e.explanation["explanation"] for e in stored)
    assert "VEN_" not in shown and "EMP_" not in shown  # swapped back for display
    assert any(name in shown for name in names)

    calls.clear()
    again = explain.explain(db, analysed, top_n=12)
    assert again == {"cases": 12, "cached": 12, "calls": 0, "explained": 12}
    assert calls == []


def test_a_failed_batch_is_tried_again_and_keeps_the_answers_so_far(
    db, analysed, calls, monkeypatch
):
    monkeypatch.setattr(get_settings(), "gemini_api_key", SecretStr("g"))
    answer, seen = client.ask, []

    def overloaded_once(*args, **kwargs):
        seen.append(1)
        if len(seen) == 1:
            raise client.LLMError("The Gemini API returned 503")
        return answer(*args, **kwargs)

    monkeypatch.setattr(client, "ask", overloaded_once)
    assert explain.explain(db, analysed, top_n=12)["explained"] == 12
    stored = db.scalars(select(CaseExplanation)).all()
    assert {e.model for e in stored} == {get_settings().gemini_model}  # who really wrote them

    def down(*args, **kwargs):
        seen.append(1)
        raise client.LLMError("down")

    monkeypatch.setattr(client, "ask", down)
    seen.clear()
    result = explain.explain(db, analysed, top_n=40)
    assert result["explained"] == 12 and len(seen) == result["calls"]  # no pointless second round
    assert result["problem"] == "down"


def test_a_used_up_daily_quota_stops_the_job_at_once(db, analysed, api_key, monkeypatch):
    seen = []

    def no_quota(system, facts, *args, **kwargs):
        seen.append(facts)
        raise client.QuotaError("The daily quota is used up")

    monkeypatch.setattr(client, "ask", no_quota)
    result = explain.explain(db, analysed, top_n=40)
    assert result["calls"] == 1 and result["problem"] == "The daily quota is used up"
    riskiest = db.scalar(select(Case).order_by(Case.risk_score.desc(), Case.id))
    assert (
        seen[0]["cases"][0]["pattern"] == riskiest.pattern
    )  # the riskiest cases get the calls there are


def test_without_a_key_the_job_finishes_with_a_note(db, analysed, monkeypatch):
    monkeypatch.setattr(get_settings(), "anthropic_api_key", None)
    job = Job(type="explain", dataset_id=analysed.id)
    db.add(job)
    db.commit()
    explain.run(job.id)
    db.expire_all()
    job = db.get(Job, job.id)
    assert (job.status, job.error, job.note) == ("finished", None, explain.NO_KEY)


# -- merchant category fallback ---------------------------------------------------


def test_unknown_merchants_get_a_category_once(db, tmp_path, api_key, calls):
    pl.DataFrame(
        {
            "claim_id": ["C1", "C2", "C3"],
            "employee_id": ["EMP-1"] * 3,
            "employee_name": ["Ann Lee"] * 3,
            "expense_date": [date(2025, 3, 3)] * 3,
            "merchant_clean": ["Zorbo Cafe", "Zorbo Cafe", "Starbucks"],
            "merchant_category": ["unknown", "unknown", "meals"],
        }
    ).write_parquet(tmp_path / "expenses.parquet")
    dataset = Dataset(name="t", status="ready", parquet_path=str(tmp_path))
    db.add(dataset)
    db.commit()

    assert merchants.classify_unknown(db, dataset) == {"unknown": 1, "categorized": 1}
    assert (
        pl.read_parquet(tmp_path / "expenses.parquet")["merchant_category"].to_list()
        == ["meals"] * 3
    )
    assert merchants.classify_unknown(db, dataset) == {"unknown": 0}
    assert len(calls) == 1
