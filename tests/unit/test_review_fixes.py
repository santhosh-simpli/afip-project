"""Regression tests for the serious findings from the code review (one per finding)."""
import io
import json
import socket
import urllib.error
import zlib
from pathlib import Path

import pytest

from afip.claude_client import AnthropicClient
from afip.errors import ClaudeError, IngestionError, OutputWriteError
from afip.models import FigureProposal, Page, RiskProposal
from afip.outputs import write_outputs
from afip.reader import read_pages
from afip.validator import validate_figures, validate_risks

FIX = Path(__file__).resolve().parents[1] / "fixtures" / "pdfs"


def _fig(metric, value, page, quote, period="FY2025"):
    return FigureProposal(metric=metric, period=period, value=value, page=page, quote=quote)


def _pages(*texts):
    return [Page(i + 1, t) for i, t in enumerate(texts)]


# Validator ------------------------------------------------------------------

def test_empty_risk_quote_is_unverified():
    pages = _pages("Some page text.")
    v = validate_risks([RiskProposal(category="guidance", page=1, quote="")], pages)
    assert v[0].status == "UNVERIFIED"


def test_truncated_amount_inside_a_longer_number_is_unverified():
    pages = _pages("Net income was $1,234,567 for the year.")
    v = validate_figures([_fig("net income", "$1,234", 1, "Net income was $1,234,567 for the year.")], pages)
    assert v[0].status == "UNVERIFIED"


@pytest.mark.parametrize("quote", [
    "We expect revenue of $2.4 to $2.5 billion in FY2026.",
    "We expect revenue of $40-$45 million in FY2026.",
    "We expect revenue of $40 – $45 million in FY2026.",
])
def test_range_written_with_currency_signs_is_unverified(quote):
    pages = _pages(quote)
    v = validate_figures([_fig("revenue", "$2.4" if " to " in quote else "$40", 1, quote, period="FY2026")], pages)
    assert v[0].status == "UNVERIFIED"


@pytest.mark.parametrize("v1, v2, q1, q2", [
    ("$2,456.8 million", "$2,465.8 million",
     "Revenue was $2,456.8 million for the year.", "Revenue was $2,465.8 million for the year."),
    ("45.2%", "45.9%", "Gross margin was 45.2%.", "Gross margin was 45.9%."),
    ("-$12.0", "-$15.0", "Net income was -$12.0.", "Net income was -$15.0."),
])
def test_units_percent_and_negative_values_still_raise_a_discrepancy(v1, v2, q1, q2):
    metric = "gross margin" if "%" in v1 else ("net income" if "-" in v1 else "revenue")
    pages = _pages(q1, q2)
    v = validate_figures([_fig(metric, v1, 1, q1), _fig(metric, v2, 2, q2)], pages)
    assert [x.status for x in v] == ["DISCREPANCY", "DISCREPANCY"]


def test_unparseable_values_with_different_text_are_flagged_not_skipped():
    pages = _pages("Revenue was $2.4k for FY2025.", "Revenue table was $2.6k for FY2025")
    v = validate_figures(
        [_fig("revenue", "$2.4k", 1, "Revenue was $2.4k for FY2025."),
         _fig("revenue", "$2.6k", 2, "Revenue table was $2.6k for FY2025")],
        pages,
    )
    assert [x.status for x in v] == ["DISCREPANCY", "DISCREPANCY"]


def test_period_labels_that_name_the_same_year_are_compared_together():
    pages = _pages("Revenue for fiscal 2025 was $2,456.8 million.", "Revenue | FY2025 | $2,465.8")
    v = validate_figures(
        [_fig("revenue", "$2,456.8", 1, "Revenue for fiscal 2025 was $2,456.8 million.", period="fiscal 2025"),
         _fig("revenue", "$2,465.8", 2, "Revenue | FY2025 | $2,465.8", period="FY2025")],
        pages,
    )
    assert [x.status for x in v] == ["DISCREPANCY", "DISCREPANCY"]


# Audit: model text must not reach the log (R16) -----------------------------

def test_injected_period_text_never_reaches_the_audit_log(tmp_path):
    from afip.pipeline import run
    from afip.config import Config
    from tests.fakes.fake_claude import FakeClaude

    reply = json.dumps({
        "figures": [{"metric": "revenue", "period": "Three months ended September revenue rose sharply",
                     "value": "$1,876.3", "page": 1,
                     "quote": "Total revenue for FY2025 was $1,876.3 million, an increase of 23.4 percent."}],
        "risks": [],
    })
    run(FIX / "positive_01_acme_10k.pdf", tmp_path, Config("k", "m"), FakeClaude(reply=reply),
        audit_path=tmp_path / "audit.jsonl")
    log = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "rose sharply" not in log


# Claude client: crashes must become ClaudeError -------------------------------

class _Resp:
    def __init__(self, body=None, read_error=None):
        self._body = body
        self._read_error = read_error

    def read(self):
        if self._read_error:
            raise self._read_error
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def _client(opener):
    return AnthropicClient(api_key="sk-x", model="m", opener=opener)


def test_non_object_json_reply_is_a_malformed_claude_error():
    c = _client(lambda req, timeout: _Resp(body=b"[]"))
    with pytest.raises(ClaudeError) as info:
        c.propose("p")
    assert info.value.reason == "malformed"


def test_connection_reset_during_read_is_a_network_claude_error():
    c = _client(lambda req, timeout: _Resp(read_error=ConnectionResetError("reset")))
    with pytest.raises(ClaudeError) as info:
        c.propose("p")
    assert info.value.reason == "network"


def test_non_string_text_block_is_a_malformed_claude_error():
    body = json.dumps({"content": [{"type": "text", "text": 5}], "stop_reason": "end_turn"}).encode()
    c = _client(lambda req, timeout: _Resp(body=body))
    with pytest.raises(ClaudeError) as info:
        c.propose("p")
    assert info.value.reason == "malformed"


# Output folder failures must be exit-6 errors, not tracebacks ----------------

def test_output_folder_that_is_a_file_is_an_output_write_error(tmp_path):
    blocker = tmp_path / "not_a_folder"
    blocker.write_text("x", encoding="utf-8")
    with pytest.raises(OutputWriteError):
        write_outputs(blocker, "brief_released", "doc.pdf", [], [])


def test_locked_old_brief_is_an_output_write_error(tmp_path, monkeypatch):
    (tmp_path / "brief.md").write_text("old", encoding="utf-8")

    def locked(self, *a, **k):
        raise PermissionError("in use by another program")

    monkeypatch.setattr(Path, "unlink", locked)
    with pytest.raises(OutputWriteError):
        write_outputs(tmp_path, "no_verified_figures", "doc.pdf", [], [])


def test_pipeline_returns_exit_6_for_an_output_folder_that_is_a_file(tmp_path):
    from afip.pipeline import run
    from afip.config import Config
    from tests.fakes.fake_claude import FakeClaude

    blocker = tmp_path / "not_a_folder"
    blocker.write_text("x", encoding="utf-8")
    reply = (FIX.parent / ".." / "fakes" / "replies" / "positive_01_acme_10k.json").read_text(encoding="utf-8")
    code, result = run(FIX / "positive_01_acme_10k.pdf", blocker, Config("k", "m"), FakeClaude(reply=reply),
                       audit_path=tmp_path / "audit.jsonl")
    assert (code, result) == (6, "output_write_failed")


# Reader: real-world PDF structures -------------------------------------------

def _pdf(objects):
    out = bytearray(b"%PDF-1.4\n")
    for n, body in enumerate(objects, start=1):
        out += f"{n} 0 obj\n".encode() + body + b"\nendobj\n"
    out += b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
    return bytes(out)


def _stream(content: bytes, compressed=False):
    if compressed:
        data = zlib.compress(content)
        head = f"<< /Length {len(data)} /Filter /FlateDecode >>\nstream\n".encode()
    else:
        data = content
        head = f"<< /Length {len(data)} >>\nstream\n".encode()
    return head + data + b"\nendstream"


def test_flate_compressed_page_content_is_read(tmp_path):
    content = b"BT /F1 10 Tf (Revenue for FY2025 was $980.4 million.) Tj ET"
    path = tmp_path / "compressed.pdf"
    path.write_bytes(_pdf([
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
        _stream(content, compressed=True),
    ]))
    pages = read_pages(path)
    assert "Revenue for FY2025 was $980.4 million." in pages[0].text


def test_text_inside_a_tj_array_is_read(tmp_path):
    content = b"BT [(Revenue was )-250(\\$2,456.8.)] TJ ET"
    path = tmp_path / "tj.pdf"
    path.write_bytes(_pdf([
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
        _stream(content),
    ]))
    assert "Revenue was $2,456.8." in read_pages(path)[0].text


def test_content_stream_array_is_read_in_order(tmp_path):
    path = tmp_path / "arr.pdf"
    path.write_bytes(_pdf([
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents [4 0 R 5 0 R] >>",
        _stream(b"BT (First line.) Tj ET"),
        _stream(b"BT (Second line.) Tj ET"),
    ]))
    text = read_pages(path)[0].text
    assert text.index("First line.") < text.index("Second line.")


def test_nested_page_tree_is_read(tmp_path):
    path = tmp_path / "nested.pdf"
    path.write_bytes(_pdf([
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Pages /Parent 2 0 R /Kids [4 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 3 0 R /Contents 5 0 R >>",
        _stream(b"BT (Nested page text.) Tj ET"),
    ]))
    pages = read_pages(path)
    assert len(pages) == 1 and "Nested page text." in pages[0].text


# Second review pass (adversarial findings) ----------------------------------

def test_boolean_page_number_is_malformed():
    from afip.extractor import extract
    from tests.fakes.fake_claude import FakeClaude
    reply = json.dumps({"figures": [{"metric": "revenue", "period": "FY2025", "value": "$1",
                                     "page": True, "quote": "x"}], "risks": []})
    with pytest.raises(ClaudeError):
        extract([Page(1, "x")], FakeClaude(reply=reply))


def test_empty_period_is_malformed():
    from afip.extractor import extract
    from tests.fakes.fake_claude import FakeClaude
    reply = json.dumps({"figures": [{"metric": "revenue", "period": "", "value": "$1",
                                     "page": 1, "quote": "x"}], "risks": []})
    with pytest.raises(ClaudeError):
        extract([Page(1, "x")], FakeClaude(reply=reply))


def test_unknown_metric_with_bad_page_is_dropped_not_an_error():
    from afip.extractor import extract
    from tests.fakes.fake_claude import FakeClaude
    reply = json.dumps({"figures": [{"metric": "sales", "page": "one"}], "risks": []})
    figures, _ = extract([Page(1, "x")], FakeClaude(reply=reply))
    assert figures == []


def test_text_shown_in_sequence_on_one_line_is_joined_without_a_space(tmp_path):
    path = tmp_path / "seq.pdf"
    path.write_bytes(_pdf([
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
        _stream(b"BT (Revenue was $2,4) Tj (56.8 million.) Tj ET"),
    ]))
    assert "Revenue was $2,456.8 million." in read_pages(path)[0].text


def test_literal_string_with_balanced_parentheses_is_read_in_full(tmp_path):
    path = tmp_path / "parens.pdf"
    path.write_bytes(_pdf([
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>",
        _stream(b"BT (Revenue (GAAP) was $2,465.8 million.) Tj ET"),
    ]))
    assert "Revenue (GAAP) was $2,465.8 million." in read_pages(path)[0].text


@pytest.mark.parametrize("quote", [
    "Gross margin of 45% to 47% is expected.",
    "Revenue was between $2,456.8 and $2,470.0 million.",
    "Revenue is expected to be mid-to-high single digits.",
])
def test_further_range_forms_are_unverified(quote):
    pages = _pages(quote)
    v = validate_figures([_fig("gross margin" if "margin" in quote else "revenue", "45%" if "45%" in quote else "$2,456.8", 1, quote)], pages)
    assert v[0].status == "UNVERIFIED"


# Decision: a quote may not cross a table-row boundary (R7 step 2) -----------

def test_quote_running_from_one_table_row_into_the_next_is_unverified():
    pages = [Page(1, "Revenue 2,456.8\nNet income 1.2")]
    v = validate_figures([_fig("revenue", "1.2", 1, "Revenue 2,456.8 Net income 1.2")], pages)
    assert v[0].status == "UNVERIFIED"


def test_risk_quote_crossing_a_table_row_is_unverified():
    pages = [Page(1, "Guidance | FY2026 | 5%\nNet income | FY2026 | 3%")]
    v = validate_risks([RiskProposal(category="guidance", page=1,
                                     quote="Guidance | FY2026 | 5% Net income | FY2026 | 3%")], pages)
    assert v[0].status == "UNVERIFIED"


def test_sentence_wrapped_onto_a_lowercase_continuation_line_still_verifies():
    pages = [Page(1, "Operating income for FY2025\nwas $402.5 million.")]
    v = validate_figures([_fig("operating income", "$402.5", 1, "Operating income for FY2025 was $402.5 million.")], pages)
    assert v[0].status == "VERIFIED"


# NF1 (vet-reviews): a table row with no pipe characters must not be joined to the next row.
# A real PDF table extracts with no "|", so the row break must be found from the next line's start.

def test_figure_quote_crossing_table_rows_without_pipes_is_unverified():
    pages = [Page(1, "Revenue FY2025 $2,465.8\nNet income FY2025 $212.7")]
    v = validate_figures([_fig("revenue", "$2,465.8", 1, "Revenue FY2025 $2,465.8 Net income FY2025 $212.7")], pages)
    assert v[0].status == "UNVERIFIED"


def test_risk_quote_crossing_table_rows_without_pipes_is_unverified():
    pages = [Page(1, "Guidance FY2026 5%\nNet income FY2026 3%")]
    v = validate_risks([RiskProposal(category="guidance", page=1,
                                     quote="Guidance FY2026 5% Net income FY2026 3%")], pages)
    assert v[0].status == "UNVERIFIED"
