"""AG-04 Quality Gate: choose the run result from validated proposals (R10, R14)."""


def decide(validated_figures, validated_risks=()) -> str:
    if any(v.status == "DISCREPANCY" for v in validated_figures):
        return "escalated_to_analyst"
    if any(v.status == "VERIFIED" for v in validated_figures):
        return "brief_released"
    return "no_verified_figures"
