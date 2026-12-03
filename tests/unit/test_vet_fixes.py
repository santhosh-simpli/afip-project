"""Failing-first tests for the eight accepted vetting items."""
import dataclasses
import json
from pathlib import Path

import pytest

from afip.errors import IngestionError
from afip.extractor import extract
from afip.models import FigureProposal, Page, RiskProposal, ValidatedFigure
from afip.outputs import write_outputs
from afip.validator import validate_figures, validate_risks
from tests.fakes.fake_claude import FakeClaude


def _fig(metric, value, page, quote, period="FY2025"):
    return FigureProposal(metric=metric, period=period, value=value, page=page, quote=quote)


# 1. Metric-to-value link (R7 steps 3-4, KTD12) -------------------------------

def test_value_belonging_to_another_metric_in_the_same_sentence_is_unverified():
    q = "Revenue for FY2025 was $980.4 million and net income was $212.7 million."
    v = validate_figures([_fig("net income", "$980.4", 1, q)], [Page(1, q)])
    assert v[0].status == "UNVERIFIED"


def test_each_metric_verifies_with_its_own_amount_in_a_two_figure_sentence():
    q = "Revenue for FY2025 was $980.4 million and net income was $212.7 million."
    v = validate_figures([_fig("revenue", "$980.4", 1, q), _fig("net income", "$212.7", 1, q)], [Page(1, q)])
    assert [x.status for x in v] == ["VERIFIED", "VERIFIED"]


def test_a_year_between_metric_and_value_is_skipped_not_taken_as_the_amount():
    q = "Revenue for fiscal 2025 was $2,465.8 million."
    v = validate_figures([_fig("revenue", "$2,465.8", 1, q)], [Page(1, q)])
    assert v[0].status == "VERIFIED"


def test_a_metric_with_no_amount_in_its_clause_is_unverified():
    q = "Revenue for FY2025 was strong, and net income was $212.7 million."
    v = validate_figures([_fig("revenue", "$212.7", 1, q)], [Page(1, q)])
    assert v[0].status == "UNVERIFIED"


def test_percentage_is_an_amount_for_the_link():
    q = "Gross margin was 45.2%."
    v = validate_figures([_fig("gross margin", "45.2%", 1, q)], [Page(1, q)])
    assert v[0].status == "VERIFIED"


# 2. Fragment quotes (R8) -----------------------------------------------------

def test_one_word_risk_quote_is_unverified():
    pages = [Page(1, "This report contains forward-looking statements. Actual results may differ.")]
    v = validate_risks([RiskProposal(category="safe_harbor", page=1, quote="statements")], pages)
    assert v[0].status == "UNVERIFIED"


def test_punctuation_only_risk_quote_is_unverified():
    v = validate_risks([RiskProposal(category="safe_harbor", page=1, quote=".")], [Page(1, "A . B .")])
    assert v[0].status == "UNVERIFIED"


# 3. Markdown table breakage (outputs) --------------------------------------

def test_pipe_and_newline_in_a_quote_do_not_break_the_brief_table(tmp_path):
    q = "Revenue | FY2025\n| $2,465.8 was reported"
    fig = ValidatedFigure(proposal=_fig("revenue", "$2,465.8", 1, q), status="VERIFIED")
    write_outputs(tmp_path, "brief_released", "doc.pdf", [fig], [])
    import re

    row = [l for l in (tmp_path / "brief.md").read_text(encoding="utf-8").splitlines() if "$2,465.8" in l][0]
    cells = re.split(r"(?<!\\)\|", row)
    assert len(cells) == 7  # leading edge, five columns, trailing edge: the quote adds no column
    assert "\\|" in row


# 4. Audit value positions in the quote's frame (R15) -----------------------

def test_value_positions_locate_the_value_on_the_page_when_the_quote_has_extra_spaces():
    from afip.pipeline import _positions

    page_text = "Revenue for FY2025 was $980.4 million."
    quote = "Revenue  for FY2025 was $980.4 million."
    qs, qe, vs, ve = _positions(quote, "$980.4", page_text)
    assert page_text[vs:ve] == "$980.4"


# 5. Fenced model reply (live replies often wrap JSON in fences) -----------

def test_reply_wrapped_in_a_json_code_fence_is_read():
    reply = "```json\n" + json.dumps({"figures": [], "risks": []}) + "\n```"
    figures, risks = extract([Page(1, "x")], FakeClaude(reply=reply))
    assert figures == [] and risks == []


# 6. No-verified brief shows an empty table, not "None." (R13) --------------

def test_no_verified_brief_has_an_empty_figures_table_with_headers(tmp_path):
    fig = ValidatedFigure(proposal=_fig("revenue", "$1", 1, "q"), status="UNVERIFIED")
    write_outputs(tmp_path, "no_verified_figures", "doc.pdf", [fig], [])
    text = (tmp_path / "brief.md").read_text(encoding="utf-8")
    assert "| Metric | Period | Value | Page | Quoted sentence |" in text
    figures_section = text.split("## Figures")[1].split("## Risk signals")[0]
    assert "None." not in figures_section


# 7. Missing content stream is an error, not silent loss --------------------

def test_a_page_whose_content_stream_is_missing_is_an_ingestion_error(tmp_path):
    from afip.reader import read_pages

    path = tmp_path / "missing_stream.pdf"
    content = b"BT (Page one has text.) Tj ET"
    path.write_bytes(
        b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 5 0 R] /Count 2 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>\nendobj\n"
        b"4 0 obj\n<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream\nendobj\n"
        b"5 0 obj\n<< /Type /Page /Parent 2 0 R /Contents 9 0 R >>\nendobj\n"
        b"%%EOF\n"
    )
    with pytest.raises(IngestionError):
        read_pages(path)


# 8. API key must not appear in the config's dict form ---------------------

def test_config_dict_form_never_contains_the_key():
    from afip.config import load_config

    cfg = load_config({"ANTHROPIC_API_KEY": "sk-secret-VALUE", "AFIP_MODEL": "m"})
    assert "sk-secret-VALUE" not in str(dataclasses.asdict(cfg))
    assert "sk-secret-VALUE" not in repr(cfg)
    assert "sk-secret-VALUE" not in str(vars(cfg))
