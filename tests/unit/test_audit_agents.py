"""BR-007: one audit line per agent, and the period can be located on the page."""
import json
from pathlib import Path

from afip.config import Config
from afip.pipeline import run
from tests.fakes.fake_claude import FakeClaude

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "pdfs"
REPLIES = ROOT / "fakes" / "replies"
CFG = Config("k", "m")


def _lines(path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]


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
