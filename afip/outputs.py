"""Output files (R9, R11-R13, R14, KTD7, KTD11).

Each file is written to a temporary name, then renamed into place. Nothing is
left behind on failure. Old brief.md and conflict-report.md are removed first.
"""
import os
from pathlib import Path

from afip.errors import OutputWriteError

BRIEF = "brief.md"
REPORT = "conflict-report.md"


def clear_old_outputs(out_dir) -> None:
    try:
        for name in (BRIEF, REPORT):
            p = Path(out_dir) / name
            if p.exists():
                p.unlink()
    except OSError as err:
        raise OutputWriteError(f"could not remove an old output file: {err}") from err


def prepare_folder(out_dir) -> None:
    """Create the output folder and clear old outputs; any failure is an OutputWriteError."""
    try:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
    except OSError as err:
        raise OutputWriteError(f"output folder cannot be used: {err}") from err
    clear_old_outputs(out_dir)


def _cell(text) -> str:
    # one line, and no stray pipe that would add a column
    return " ".join(str(text).split()).replace("|", "\\|")


def _table(rows):
    lines = ["| Metric | Period | Value | Page | Quoted sentence |", "|---|---|---|---|---|"]
    for f in rows:
        lines.append(f"| {_cell(f.proposal.metric)} | {_cell(f.proposal.period)} | {_cell(f.proposal.value)} | {f.proposal.page} | {_cell(f.proposal.quote)} |")
    return lines


def _brief_text(result, doc_name, figures, risks):
    verified = [f for f in figures if f.status == "VERIFIED"]
    verified_risks = [r for r in risks if r.status == "VERIFIED"]
    verified_metrics = {f.proposal.metric for f in verified}
    withheld = sorted({f.proposal.metric for f in figures if f.status != "VERIFIED"} - verified_metrics)

    lines = [f"# AFIP brief", "", f"Document: {doc_name}", ""]
    if result == "no_verified_figures":
        lines += ["No figure could be verified, so no figures are released.", ""]
    lines += ["## Figures", ""]
    lines += _table(verified)
    lines += ["", "## Risk signals", ""]
    if verified_risks:
        lines += ["| Category | Page | Quoted sentence |", "|---|---|---|"]
        for r in verified_risks:
            lines.append(f"| {_cell(r.proposal.category)} | {r.proposal.page} | {_cell(r.proposal.quote)} |")
    else:
        lines.append("None.")
    lines += ["", "## Withheld metrics", ""]
    lines += [f"- {m}" for m in withheld] if withheld else ["None."]
    return "\n".join(lines) + "\n"


def _report_text(doc_name, figures):
    lines = [f"# Conflict report", "", f"Document: {doc_name}", "", "The filing states the same metric and period with different values. The brief is held for analyst review.", ""]
    for metric_period in sorted({(f.proposal.metric, f.proposal.period) for f in figures if f.status == "DISCREPANCY"}):
        metric, period = metric_period
        lines.append(f"## {metric}, {period}")
        for f in figures:
            if (f.proposal.metric, f.proposal.period) != metric_period:
                continue
            if f.status == "DISCREPANCY":
                lines.append(f"- {f.proposal.value} on page {f.proposal.page}")
            elif f.status == "UNVERIFIED":
                lines.append(f"- value withheld, mention on page {f.proposal.page}")
        lines.append("")
    return "\n".join(lines) + "\n"


def _write_atomic(out_dir: Path, name: str, text: str, written: list):
    final = out_dir / name
    tmp = out_dir / (name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, final)
    except OSError as err:
        raise OutputWriteError(f"could not write {name}") from err
    finally:
        if tmp.exists():
            tmp.unlink()
    written.append(final)


def write_outputs(out_dir, result, doc_name, figures, risks):
    out_dir = Path(out_dir)
    prepare_folder(out_dir)
    written = []
    try:
        if result == "brief_released" or result == "no_verified_figures":
            _write_atomic(out_dir, BRIEF, _brief_text(result, doc_name, figures, risks), written)
        elif result == "escalated_to_analyst":
            _write_atomic(out_dir, REPORT, _report_text(doc_name, figures), written)
    except OutputWriteError:
        for p in written:
            p.unlink(missing_ok=True)
        raise
    return written
