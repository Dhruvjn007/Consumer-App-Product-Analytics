"""Checks src/stats_utils.py against scipy / statsmodels reference results."""
import numpy as np
import pytest
from scipy import stats
from statsmodels.stats.proportion import proportions_ztest

from src.stats_utils import (bootstrap_ci, required_sample_size_proportions, srm_check,
                             two_proportion_ztest, welch_ttest)


def test_two_proportion_ztest_matches_statsmodels():
    res = two_proportion_ztest(400, 1000, 450, 1000)
    z_ref, p_ref = proportions_ztest([450, 400], [1000, 1000])
    assert res["z"] == pytest.approx(z_ref)
    assert res["p_value"] == pytest.approx(p_ref)
    assert res["abs_lift"] == pytest.approx(0.05)
    assert res["ci_low"] < 0.05 < res["ci_high"]


def test_welch_ttest_matches_scipy():
    rng = np.random.default_rng(0)
    a, b = rng.normal(10, 2, 300), rng.normal(10.5, 3, 250)
    res = welch_ttest(a, b)
    t_ref, p_ref = stats.ttest_ind(b, a, equal_var=False)
    assert res["t"] == pytest.approx(t_ref)
    assert res["p_value"] == pytest.approx(p_ref)
    ci = stats.ttest_ind(b, a, equal_var=False).confidence_interval()
    assert res["ci_low"] == pytest.approx(ci.low)
    assert res["ci_high"] == pytest.approx(ci.high)


def test_bootstrap_ci_close_to_welch_ci():
    rng = np.random.default_rng(1)
    a, b = rng.normal(100, 15, 2000), rng.normal(103, 15, 2000)
    boot = bootstrap_ci(a, b, n_resamples=5000)
    welch = welch_ttest(a, b)
    assert boot["ci_low"] == pytest.approx(welch["ci_low"], abs=0.3)
    assert boot["ci_high"] == pytest.approx(welch["ci_high"], abs=0.3)


def test_srm_check():
    ok = srm_check([5000, 5050])
    assert not ok["srm_detected"]
    assert ok["p_value"] == pytest.approx(stats.chisquare([5000, 5050]).pvalue)
    bad = srm_check([5000, 5600])
    assert bad["srm_detected"]


def test_required_sample_size_reasonable():
    # classic rule of thumb: n ~ 16 * p(1-p) / delta^2
    n = required_sample_size_proportions(0.40, 0.02)
    rule = 16 * 0.40 * 0.60 / 0.02 ** 2
    assert 0.9 * rule < n < 1.1 * rule
    # bigger effects need fewer samples
    assert required_sample_size_proportions(0.40, 0.04) < n
