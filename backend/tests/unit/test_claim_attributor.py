import pytest

from app.services.answer_validation.claim_attributor import ClaimAttributor, Evidence, split_claims


EV = [
    Evidence(1, "INC-0001", "P1 Core Network Outage. Severity: P1. Mumbai Metro Circle, 380,000 subscribers.", "Internal"),
    Evidence(2, "PROJ-0003", "Project 5G Core Upgrade led by Oni Kannan.", "Internal"),
]


def lookup(ids):
    return {"RC-0001": "Restricted", "ACT-0001": "Confidential"}


class FakeLLM:
    api_keys = ["x"]

    def __init__(self, verdicts):
        self.verdicts = verdicts

    async def chat_completion(self, messages, temperature=0, max_tokens=0):
        import json
        return json.dumps([{"c": i, "supported": v, "evidence": [1]} for i, v in enumerate(self.verdicts)])


def test_split_claims_handles_bullets_and_headings():
    txt = "## Summary:\n- INC-0001 was a P1 outage [1].\n- It affected 380,000 subscribers [1]. It was in Mumbai."
    cl = split_claims(txt)
    assert cl[0].startswith("INC-0001 was a P1")
    assert len(cl) == 3


@pytest.mark.asyncio
async def test_clearance_violation_removed_even_if_llm_says_supported():
    a = ClaimAttributor(llm_client=FakeLLM([True, True]), label_lookup=lookup)
    ans = "INC-0001 was a P1 outage [1]. Its root cause is recorded in RC-0001 as firmware 21.4R3-S2."
    out = await a.attribute("What happened in INC-0001?", ans, EV, "Internal")
    assert "RC-0001" not in out["answer_text"]
    assert "21.4R3-S2" not in out["answer_text"]
    assert out["summary"]["removed"] == {"clearance_violation": 1}


@pytest.mark.asyncio
async def test_ungrounded_identifier_removed():
    a = ClaimAttributor(llm_client=None, label_lookup=lambda ids: {})
    ans = "INC-0001 was a P1 outage in Mumbai [1]. It was fixed by ACT-0099."
    out = await a.attribute("q", ans, EV, "Internal")
    assert "ACT-0099" not in out["answer_text"]
    assert out["summary"]["removed"].get("ungrounded_identifier") == 1


@pytest.mark.asyncio
async def test_lexical_fallback_keeps_supported_claim():
    a = ClaimAttributor(llm_client=None, label_lookup=lambda ids: {})
    out = await a.attribute("q", "The 5G Core Upgrade project was led by Oni Kannan [2].", EV, "Internal")
    assert "Oni Kannan" in out["answer_text"]
    assert out["trace"][0]["evidence_ids"] == ["PROJ-0003"]


@pytest.mark.asyncio
async def test_llm_unsupported_claim_removed_and_safe_fallback():
    a = ClaimAttributor(llm_client=FakeLLM([False]), label_lookup=lambda ids: {})
    out = await a.attribute("q", "The outage was caused by a solar flare.", EV, "Internal")
    assert out["answer_text"].startswith("I could not find enough authorized evidence")
