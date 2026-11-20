from afip.models import METRICS, RISK_CATEGORIES, is_known_metric, is_known_category


def test_exactly_the_ten_closed_metric_names():
    assert list(METRICS) == [
        "revenue",
        "net income",
        "diluted EPS",
        "operating income",
        "EBITDA",
        "gross margin",
        "adjusted EBITDA",
        "adjusted diluted EPS",
        "cloud revenue",
        "enterprise services revenue",
    ]


def test_exactly_the_six_risk_categories():
    assert list(RISK_CATEGORIES) == [
        "safe_harbor",
        "guidance",
        "guidance_revision",
        "acquisition",
        "regulatory_investigation",
        "qualified_projection",
    ]


def test_a_name_outside_the_closed_list_is_rejected():
    assert is_known_metric("revenue")
    assert not is_known_metric("sales")
    assert is_known_category("guidance")
    assert not is_known_category("rumour")
