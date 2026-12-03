import json

from afip.audit import append_run, proposal_entry


def test_run_record_is_one_json_line_with_identifiers_and_result(tmp_path):
    log = tmp_path / "audit.jsonl"
    append_run(log, {
        "run_id": "r1", "file_name": "doc.pdf", "sha256": "ab" * 32,
        "stage": "Quality Gate", "timestamp": "2026-11-20T10:00:00", "result": "brief_released",
        "proposals": [],
    })
    lines = log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["run_id"] == "r1" and rec["result"] == "brief_released" and rec["stage"] == "Quality Gate"


def test_appending_adds_a_line_and_never_rewrites(tmp_path):
    log = tmp_path / "audit.jsonl"
    append_run(log, {"run_id": "a", "result": "brief_released", "proposals": []})
    append_run(log, {"run_id": "b", "result": "ingestion_error", "proposals": []})
    assert [json.loads(l)["run_id"] for l in log.read_text(encoding="utf-8").splitlines()] == ["a", "b"]


def test_proposal_entry_holds_locations_and_status_only():
    entry = proposal_entry(
        metric="revenue", period="FY2025", status="VERIFIED", page=1,
        quote_start=0, quote_end=40, value_start=20, value_end=27,
    )
    assert set(entry) == {"metric", "period", "status", "page", "quote_start", "quote_end", "value_start", "value_end",
                      "period_start", "period_end"}
    assert "quote" not in entry and "value" not in entry


def test_no_document_text_or_value_appears_in_the_log(tmp_path):
    log = tmp_path / "audit.jsonl"
    append_run(log, {
        "run_id": "r", "result": "brief_released", "stage": "Quality Gate",
        "proposals": [proposal_entry(metric="revenue", period="FY2025", status="VERIFIED", page=1,
                                     quote_start=0, quote_end=40, value_start=20, value_end=27)],
    })
    text = log.read_text(encoding="utf-8")
    assert "Revenue for FY2025 was" not in text
    assert "$980.4" not in text
