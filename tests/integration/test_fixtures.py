import json
from pathlib import Path

import pytest

from afip.config import Config
from afip.pipeline import run
from afip.reader import read_pages
from tests.fakes.fake_claude import FakeClaude

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "fixtures" / "pdfs"
REPLIES = ROOT / "fakes" / "replies"
MANIFEST = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
CFG = Config(api_key="sk-offline-test", model="fake-model")


@pytest.mark.parametrize("name", sorted(MANIFEST))
def test_fixture_gives_its_manifest_result_and_exit_code(name, tmp_path):
    spec = MANIFEST[name]
    reply_file = REPLIES / f"{name}.json"
    client = FakeClaude(reply=reply_file.read_text(encoding="utf-8")) if reply_file.exists() else FakeClaude(
        error=AssertionError("model must not be called for this fixture")
    )
    code, result = run(FIX / spec["file"], tmp_path, CFG, client, audit_path=tmp_path / "audit.jsonl")
    assert result == spec["expected_result"]
    assert code == spec["exit_code"]


@pytest.mark.parametrize("name", [n for n in MANIFEST if MANIFEST[n]["expected_result"] == "brief_released"])
def test_every_figure_in_a_released_brief_has_a_quote_found_on_its_page(name, tmp_path):
    client = FakeClaude(reply=(REPLIES / f"{name}.json").read_text(encoding="utf-8"))
    run(FIX / f"{name}.pdf", tmp_path, CFG, client, audit_path=tmp_path / "audit.jsonl")
    pages = {p.number: p.text.replace("\n", " ") for p in read_pages(FIX / f"{name}.pdf")}
    reply = json.loads((REPLIES / f"{name}.json").read_text(encoding="utf-8"))
    brief = (tmp_path / "brief.md").read_text(encoding="utf-8")
    assert any(fig["quote"] in brief for fig in reply["figures"])  # the check must not pass vacuously
    for fig in reply["figures"]:
        if fig["quote"] in brief:
            assert fig["quote"] in pages[fig["page"]]
    assert "$999,999" not in brief


def test_escalation_report_names_both_values_and_both_pages(tmp_path):
    # AE5 / R10: a discrepancy escalates with both values and both pages in the report.
    name = "level_04_harbor_cross_document_discrepancy"
    client = FakeClaude(reply=(REPLIES / f"{name}.json").read_text(encoding="utf-8"))
    code, result = run(FIX / f"{name}.pdf", tmp_path, CFG, client, audit_path=tmp_path / "audit.jsonl")
    assert (code, result) == (2, "escalated_to_analyst")
    report = (tmp_path / "conflict-report.md").read_text(encoding="utf-8")
    assert "$2,104.0" in report and "$2,140.0" in report
    assert "page 1" in report and "page 2" in report
    assert not (tmp_path / "brief.md").exists()
