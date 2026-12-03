"""Runs the four stages in order and maps each result to its exit code (R14).

Order (KTD7, KTD11): clear old outputs, read, extract, validate, decide,
write outputs, append the audit record last. A failed write removes what was
written and exits 6.
"""
import hashlib
import sys
import uuid
from datetime import datetime
from pathlib import Path

from afip.audit import append_run, proposal_entry
from afip.errors import ClaudeError, IngestionError, OutputWriteError
from afip.extractor import extract
import re

from afip.outputs import prepare_folder, write_outputs

_PERIOD = re.compile(r"(?:FY|fiscal)?\s?\d{4}(?:\s?Q[1-4])?|Q[1-4](?:\s?\d{4})?", re.IGNORECASE)


def _safe_period(period: str) -> str:
    """Only short period labels such as FY2025 or Q3 reach the audit log (R16)."""
    return period if _PERIOD.fullmatch((period or "").strip()) else "other"
from afip.quality_gate import decide
from afip.reader import read_pages
from afip.validator import validate_figures, validate_risks

EXIT_CODES = {
    "brief_released": 0,
    "escalated_to_analyst": 2,
    "no_verified_figures": 3,
    "ingestion_error": 4,
    "claude_error": 5,
    "output_write_failed": 6,
}


def _sha256(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def _positions(quote, value, page_text):
    flat = " ".join(page_text.split())
    flat_q = " ".join(quote.split()) if quote else ""
    qs = flat.find(flat_q) if flat_q else -1
    if qs < 0:
        return None, None, None, None
    qe = qs + len(flat_q)
    v = " ".join((value or "").split())
    vs = flat_q.find(v) if v else -1
    if vs < 0:
        return qs, qe, None, None
    return qs, qe, qs + vs, qs + vs + len(v)


def _period_positions(quote, period, page_text):
    """Where the period label sits on the page, so the brief's period can be rebuilt (BR-007)."""
    flat = " ".join(page_text.split())
    flat_q = " ".join(quote.split()) if quote else ""
    p = " ".join((period or "").split())
    qs = flat.find(flat_q) if flat_q else -1
    ps = flat_q.find(p) if (p and qs >= 0) else -1
    if ps < 0:
        return None, None
    return qs + ps, qs + ps + len(p)


def _audit(audit_path, base, result, stage, proposals):
    # One line per agent (BR-007): "agent" names the stage that wrote it.
    record = dict(base, agent=stage, result=result, stage=stage,
                  timestamp=datetime.now().isoformat(timespec="seconds"), proposals=proposals)
    append_run(audit_path, record)


def run(pdf, out_dir, config, client, audit_path):
    pdf = Path(pdf)
    out_dir = Path(out_dir)
    audit_path = Path(audit_path)
    base = {"run_id": uuid.uuid4().hex, "file_name": pdf.name, "sha256": _sha256(pdf), "agent": "afip"}

    try:
        prepare_folder(out_dir)
    except OutputWriteError:
        return EXIT_CODES["output_write_failed"], "output_write_failed"

    try:
        pages = read_pages(pdf)
    except IngestionError as err:
        _safe_audit(audit_path, base, "ingestion_error", "Reader", [])
        print(f"Error: {err}", file=sys.stderr)  # BR-001: the message names the file
        return EXIT_CODES["ingestion_error"], "ingestion_error"
    _safe_audit(audit_path, base, "read_ok", "Reader", [])

    try:
        figures, risks = extract(pages, client)
    except ClaudeError:
        _safe_audit(audit_path, base, "claude_error", "Extractor", [])
        return EXIT_CODES["claude_error"], "claude_error"
    _safe_audit(audit_path, base, "proposed", "Extractor", [])

    vf = validate_figures(figures, pages)
    vr = validate_risks(risks, pages)
    _safe_audit(audit_path, base, "validated", "Validator", [])
    result = decide(vf, vr)

    page_text = {p.number: p.text for p in pages}
    proposals = []
    for v in vf:
        p = v.proposal
        qs, qe, vs, ve = _positions(p.quote, p.value, page_text.get(p.page, ""))
        ps, pe = _period_positions(p.quote, p.period, page_text.get(p.page, ""))
        proposals.append(proposal_entry(p.metric, _safe_period(p.period), v.status, p.page, qs, qe, vs, ve, ps, pe))
    for v in vr:
        p = v.proposal
        qs, qe, _, _ = _positions(p.quote, "", page_text.get(p.page, ""))
        proposals.append(proposal_entry(p.category, "", v.status, p.page, qs, qe, None, None))

    try:
        written = write_outputs(out_dir, result, pdf.name, vf, vr)
    except OutputWriteError:
        _safe_audit(audit_path, base, "output_write_failed", "Quality Gate", proposals)
        return EXIT_CODES["output_write_failed"], "output_write_failed"

    try:
        _audit(audit_path, base, result, "Quality Gate", proposals)
    except OSError:
        for p in written:
            p.unlink(missing_ok=True)
        return EXIT_CODES["output_write_failed"], "output_write_failed"

    return EXIT_CODES[result], result


def _safe_audit(audit_path, base, result, stage, proposals):
    try:
        _audit(audit_path, base, result, stage, proposals)
    except OSError:
        pass  # the result still stands; the record could not be written
