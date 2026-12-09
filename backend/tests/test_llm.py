"""PII masking for LLM payloads."""

from app.services.llm.pii import Masker, token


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
