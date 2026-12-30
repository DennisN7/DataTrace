"""Score = share of evaluated values that passed, per dimension; overall = mean of applicable dimensions."""
DIMENSIONS = ["Completeness", "Uniqueness", "Validity", "Consistency"]


def score(checks):
    totals = checks.groupby("Dimension")[["Evaluated", "Failed"]].sum()
    scores = {d: round(float(100 * (1 - totals.Failed[d] / totals.Evaluated[d])), 1) if d in totals.index else None
              for d in DIMENSIONS}
    valid = [v for v in scores.values() if v is not None]
    return (round(sum(valid) / len(valid), 1) if valid else None), scores
