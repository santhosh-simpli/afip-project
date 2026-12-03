"""BR-007: one audit line per agent, and the period can be located on the page."""
import json
from pathlib import Path

import pytest

from afip.config import Config
from afip.models import METRIC_KEYWORDS
from afip.pipeline import run
from afip.reader import read_pages
from tests.fakes.fake_claude import FakeClaude

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "pdfs"
REPLIES = ROOT / "fakes" / "replies"
MANIFEST = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
RELEASED = [n for n in MANIFEST if MANIFEST[n]["expected_result"] == "brief_released"]
CFG = Config("k", "m")


def _lines(path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]


def _flat(text):
    return " ".join(text.split())


def test_each_agent_writes_its_own_line(tmp_path):
    name = "positive_01_acme_10k"
    client = FakeClaude(reply=(REPLIES / f"{name}.json").read_text(encoding="utf-8"))
    run(FIX / f"{name}.pdf", tmp_path, CFG, client, audit_path=tmp_path / "audit.jsonl")
    recs = _lines(tmp_path / "audit.jsonl")
    assert [r["agent"] for r in recs] == ["Reader", "Extractor", "Validator", "Quality Gate"]
    assert len({r["run_id"] for r in recs}) == 1
    assert recs[-1]["result"] == "brief_released" and recs[-1]["proposals"]
    for r in recs:
        assert {"run_id", "file_name", "sha256", "agent", "timestamp", "result"} <= r.keys()


def test_reader_failure_stops_at_the_reader_line(tmp_path):
    run(FIX / "negative_06_truncated_file.pdf", tmp_path, CFG, FakeClaude(), audit_path=tmp_path / "audit.jsonl")
    recs = _lines(tmp_path / "audit.jsonl")
    assert [r["agent"] for r in recs] == ["Reader"] and recs[0]["result"] == "ingestion_error"


def test_period_position_is_recorded_without_the_period_text(tmp_path):
    name = "positive_01_acme_10k"
    client = FakeClaude(reply=(REPLIES / f"{name}.json").read_text(encoding="utf-8"))
    run(FIX / f"{name}.pdf", tmp_path, CFG, client, audit_path=tmp_path / "audit.jsonl")
    props = _lines(tmp_path / "audit.jsonl")[-1]["proposals"]
    assert any(p["period_start"] is not None and p["period_end"] > p["period_start"] for p in props)


# D12: the figure offsets locate the quote and value in the whitespace-flattened page text.

@pytest.mark.parametrize("name", RELEASED)
def test_figure_offsets_slice_the_flattened_page_to_its_quote_and_value(name, tmp_path):
    reply = json.loads((REPLIES / f"{name}.json").read_text(encoding="utf-8"))
    run(FIX / f"{name}.pdf", tmp_path, CFG, FakeClaude(reply=json.dumps(reply)), audit_path=tmp_path / "audit.jsonl")
    props = _lines(tmp_path / "audit.jsonl")[-1]["proposals"]
    figure_entries = [p for p in props if p["period"] != ""]  # risk entries carry no period
    # The extractor drops figures whose metric is outside the closed list, so pair only the kept ones.
    kept = [f for f in reply["figures"] if f["metric"] in METRIC_KEYWORDS]
    verified = [(e, f) for e, f in zip(figure_entries, kept) if e["status"] == "VERIFIED"]
    assert len(figure_entries) == len(kept)
    pages = {p.number: _flat(p.text) for p in read_pages(FIX / f"{name}.pdf")}
    for entry, fig in verified:
        flat = pages[entry["page"]]
        assert flat[entry["quote_start"]:entry["quote_end"]] == _flat(fig["quote"])
        assert flat[entry["value_start"]:entry["value_end"]] == _flat(fig["value"])


# R3 / BR-007 / D14: risk signals get an audit entry with the same kind of position record.

def test_validated_risk_signal_entry_slices_the_flattened_page_to_its_quote(tmp_path):
    name = "negative_03_epsilon_buried_risks"
    reply = json.loads((REPLIES / f"{name}.json").read_text(encoding="utf-8"))
    run(FIX / f"{name}.pdf", tmp_path, CFG, FakeClaude(reply=json.dumps(reply)), audit_path=tmp_path / "audit.jsonl")
    text = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    props = _lines(tmp_path / "audit.jsonl")[-1]["proposals"]
    risk_entries = [p for p in props if p["period"] == ""]
    assert len(risk_entries) == len(reply["risks"])
    pages = {p.number: _flat(p.text) for p in read_pages(FIX / f"{name}.pdf")}
    for entry, risk in zip(risk_entries, reply["risks"]):
        assert entry["metric"] == risk["category"]
        assert entry["value_start"] is None and entry["value_end"] is None
        if entry["status"] == "VERIFIED":
            flat = pages[entry["page"]]
            assert flat[entry["quote_start"]:entry["quote_end"]] == _flat(risk["quote"])
    assert all(risk["quote"] not in text for risk in reply["risks"])


def test_unvalidated_risk_signal_entry_is_unverified_and_holds_no_quote_text(tmp_path):
    quote = "Guidance for FY2026 was raised substantially across every line of the business."
    reply = {"figures": [], "risks": [{"category": "guidance", "page": 1, "quote": quote}]}
    run(FIX / "positive_01_acme_10k.pdf", tmp_path, CFG, FakeClaude(reply=json.dumps(reply)),
        audit_path=tmp_path / "audit.jsonl")
    props = _lines(tmp_path / "audit.jsonl")[-1]["proposals"]
    entry = next(p for p in props if p["metric"] == "guidance")
    assert entry["status"] == "UNVERIFIED"
    assert entry["quote_start"] is None and entry["quote_end"] is None
    assert quote not in (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
