import dataclasses
import json

import pytest

from afip.errors import ClaudeError
from afip.extractor import extract
from afip.models import Page
from tests.fakes.fake_claude import FakeClaude

PAGES = [Page(1, "Revenue for FY2025 was $980.4 million.")]


def _reply(figures=None, risks=None):
    return json.dumps({"figures": figures or [], "risks": risks or []})


def test_valid_reply_becomes_proposals_with_page_and_quote():
    reply = _reply(
        figures=[
            {"metric": "revenue", "period": "FY2025", "value": "$980.4", "page": 1,
             "quote": "Revenue for FY2025 was $980.4 million."}
        ]
    )
    figures, risks = extract(PAGES, FakeClaude(reply=reply))
    assert len(figures) == 1
    assert figures[0].metric == "revenue"
    assert figures[0].page == 1
    assert figures[0].quote == "Revenue for FY2025 was $980.4 million."
    assert risks == []


def test_unknown_metric_is_dropped():
    reply = _reply(figures=[
        {"metric": "sales", "period": "FY2025", "value": "$1", "page": 1, "quote": "x"}
    ])
    figures, _ = extract(PAGES, FakeClaude(reply=reply))
    assert figures == []


def test_unknown_risk_category_is_dropped():
    reply = _reply(risks=[{"category": "rumour", "page": 1, "quote": "x"}])
    _, risks = extract(PAGES, FakeClaude(reply=reply))
    assert risks == []


def test_valid_risk_proposal_keeps_category_page_and_quote():
    quote = "This report contains forward-looking statements."
    reply = _reply(risks=[{"category": "safe_harbor", "page": 1, "quote": quote}])
    _, risks = extract(PAGES, FakeClaude(reply=reply))
    assert len(risks) == 1
    assert risks[0].category == "safe_harbor"
    assert risks[0].page == 1
    assert risks[0].quote == quote


def test_malformed_json_is_a_claude_error():
    with pytest.raises(ClaudeError) as info:
        extract(PAGES, FakeClaude(reply="{not json"))
    assert info.value.reason == "malformed"


def test_missing_field_is_a_claude_error():
    reply = json.dumps({"figures": [{"metric": "revenue"}], "risks": []})
    with pytest.raises(ClaudeError) as info:
        extract(PAGES, FakeClaude(reply=reply))
    assert info.value.reason == "malformed"


def test_a_model_failure_passes_through_as_claude_error():
    with pytest.raises(ClaudeError):
        extract(PAGES, FakeClaude(error=ClaudeError("auth")))


def test_proposals_carry_no_status_field():
    from afip.models import FigureProposal

    assert "status" not in {f.name for f in dataclasses.fields(FigureProposal)}
