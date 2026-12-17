"""Retain the annual arm estimator after a three-season trial on new data."""

from statistics import mean

from tools.check_ratings import errors, read_sample


def test_single_season_outfield_arm():
    """Bucket zero of the 2025ML comparison contains 61 new arms. Annual
    assists matched 14 exactly and 33 within one grade, against 10 and
    30 for the three-year model. Neither explains reputation well.
    """
    losses = errors(read_sample(), trial=True)
    annual = [mean(es) for es in losses["outfield arm"].values()]
    pooled = [mean(es) for es in losses["arm trial"].values()]
    assert len(annual) == len(pooled) == 61
    assert annual.count(0) >= 14
    assert sum(e <= 1 for e in annual) >= 33
    assert mean(annual) <= 1.460
    assert mean(annual) < mean(pooled)
