from afip.models import FigureProposal, RiskProposal, ValidatedFigure, ValidatedRisk
from afip.quality_gate import decide


def _vf(metric, status, value="$1", page=1, period="FY2025"):
    return ValidatedFigure(
        proposal=FigureProposal(metric=metric, period=period, value=value, page=page, quote="q"),
        status=status,
    )


def _vr(status, category="guidance"):
    return ValidatedRisk(proposal=RiskProposal(category=category, page=1, quote="q"), status=status)


def test_discrepancy_holds_the_brief():
    assert decide([_vf("revenue", "DISCREPANCY"), _vf("revenue", "DISCREPANCY")], []) == "escalated_to_analyst"


def test_no_verified_figure_is_no_verified_figures():
    assert decide([_vf("revenue", "UNVERIFIED")], [_vr("VERIFIED")]) == "no_verified_figures"


def test_verified_figure_without_discrepancy_releases_the_brief():
    assert decide([_vf("revenue", "VERIFIED")], []) == "brief_released"


def test_risk_signals_alone_do_not_release_a_brief():
    assert decide([], [_vr("VERIFIED")]) == "no_verified_figures"
