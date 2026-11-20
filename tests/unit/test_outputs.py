import pytest

from afip.errors import OutputWriteError
from afip.models import FigureProposal, RiskProposal, ValidatedFigure, ValidatedRisk
from afip.outputs import write_outputs


def _vf(metric, status, value, page=1, quote="q", period="FY2025"):
    return ValidatedFigure(
        proposal=FigureProposal(metric=metric, period=period, value=value, page=page, quote=quote),
        status=status,
    )


def _vr(status, category="safe_harbor", page=2, quote="This report contains forward-looking statements."):
    return ValidatedRisk(proposal=RiskProposal(category=category, page=page, quote=quote), status=status)


def test_released_brief_has_figures_risks_and_withheld_names(tmp_path):
    figs = [
        _vf("revenue", "VERIFIED", "$980.4", quote="Revenue for FY2025 was $980.4 million."),
        _vf("net income", "UNVERIFIED", "$100"),
    ]
    write_outputs(tmp_path, "brief_released", "doc.pdf", figs, [_vr("VERIFIED")])
    text = (tmp_path / "brief.md").read_text(encoding="utf-8")
    assert "doc.pdf" in text
    assert "$980.4" in text
    assert "Revenue for FY2025 was $980.4 million." in text
    assert "forward-looking statements" in text
    assert "net income" in text  # withheld by name
    assert "$100" not in text  # withheld value never shown


def test_withheld_only_brief_for_no_verified_figures_has_no_values(tmp_path):
    figs = [_vf("revenue", "UNVERIFIED", "40"), _vf("net income", "UNVERIFIED", "$100")]
    write_outputs(tmp_path, "no_verified_figures", "doc.pdf", figs, [])
    text = (tmp_path / "brief.md").read_text(encoding="utf-8")
    assert "revenue" in text and "net income" in text
    assert "40" not in text and "$100" not in text
    assert not (tmp_path / "conflict-report.md").exists()


def test_conflict_report_shows_verified_values_and_pages_only(tmp_path):
    figs = [
        _vf("revenue", "DISCREPANCY", "$2,456.8", page=1),
        _vf("revenue", "DISCREPANCY", "$2,465.8", page=2),
        _vf("revenue", "UNVERIFIED", "$9,999.0", page=3),
    ]
    write_outputs(tmp_path, "escalated_to_analyst", "doc.pdf", figs, [])
    text = (tmp_path / "conflict-report.md").read_text(encoding="utf-8")
    assert "$2,456.8" in text and "$2,465.8" in text
    assert "page 1" in text and "page 2" in text
    assert "9,999" not in text
    assert not (tmp_path / "brief.md").exists()


def test_old_brief_and_report_are_removed_before_a_new_run_writes(tmp_path):
    (tmp_path / "brief.md").write_text("old released brief", encoding="utf-8")
    (tmp_path / "conflict-report.md").write_text("old report", encoding="utf-8")
    write_outputs(tmp_path, "no_verified_figures", "doc.pdf", [_vf("revenue", "UNVERIFIED", "1")], [])
    assert "old released brief" not in (tmp_path / "brief.md").read_text(encoding="utf-8")
    assert not (tmp_path / "conflict-report.md").exists()


def test_no_temporary_files_are_left_behind(tmp_path):
    write_outputs(tmp_path, "brief_released", "doc.pdf", [_vf("revenue", "VERIFIED", "$1", quote="Revenue $1.")], [])
    assert sorted(p.name for p in tmp_path.iterdir()) == ["brief.md"]


def test_a_failed_rename_raises_output_write_error_and_leaves_no_partial_file(tmp_path, monkeypatch):
    import afip.outputs as outputs

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(outputs.os, "replace", boom)
    with pytest.raises(OutputWriteError):
        write_outputs(tmp_path, "brief_released", "doc.pdf", [_vf("revenue", "VERIFIED", "$1", quote="Revenue $1.")], [])
    assert not (tmp_path / "brief.md").exists()
    assert [p for p in tmp_path.iterdir() if p.suffix == ".tmp"] == []
