"""
Statistics helpers for the A/B test (and anywhere else we compare groups).

Every function returns a plain dict so results are easy to print or put in a
DataFrame. Each one is checked against scipy / statsmodels in
tests/test_stats_utils.py.
"""
import numpy as np
from scipy import stats
from statsmodels.stats.power import NormalIndPower
from statsmodels.stats.proportion import proportion_effectsize


def two_proportion_ztest(success_a, n_a, success_b, n_b, alpha=0.05):
    """
    Compare two conversion rates (A = control, B = treatment).

    - The test statistic uses the POOLED rate (null hypothesis: both rates equal).
    - The confidence interval for the difference uses the UNPOOLED standard error.
    Returns absolute lift (B - A), relative lift, z, two-sided p-value and CI.
    """
    p_a, p_b = success_a / n_a, success_b / n_b
    p_pool = (success_a + success_b) / (n_a + n_b)
    se_pool = np.sqrt(p_pool * (1 - p_pool) * (1 / n_a + 1 / n_b))
    z = (p_b - p_a) / se_pool
    p_value = 2 * stats.norm.sf(abs(z))

    se_diff = np.sqrt(p_a * (1 - p_a) / n_a + p_b * (1 - p_b) / n_b)
    z_crit = stats.norm.ppf(1 - alpha / 2)
    diff = p_b - p_a
    return {
        "rate_a": p_a, "rate_b": p_b,
        "abs_lift": diff, "rel_lift": diff / p_a,
        "ci_low": diff - z_crit * se_diff, "ci_high": diff + z_crit * se_diff,
        "rel_ci_low": (diff - z_crit * se_diff) / p_a, "rel_ci_high": (diff + z_crit * se_diff) / p_a,
        "z": z, "p_value": p_value,
    }


def welch_ttest(a, b, alpha=0.05):
    """
    Welch's t-test for a difference in means (does not assume equal variances).
    Returns mean_a, mean_b, diff (b - a), relative diff, t, p-value and a
    Welch-Satterthwaite confidence interval for the difference.
    """
    a, b = np.asarray(a, float), np.asarray(b, float)
    t, p = stats.ttest_ind(b, a, equal_var=False)
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    se = np.sqrt(va + vb)
    dof = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
    t_crit = stats.t.ppf(1 - alpha / 2, dof)
    diff = b.mean() - a.mean()
    return {"mean_a": a.mean(), "mean_b": b.mean(), "diff": diff, "rel_diff": diff / a.mean(),
            "ci_low": diff - t_crit * se, "ci_high": diff + t_crit * se,
            "t": t, "p_value": p, "dof": dof}


def bootstrap_ci(a, b, n_resamples=5000, alpha=0.05, seed=42):
    """
    Percentile bootstrap CI for the difference in means (b - a).
    Resamples each group with replacement n_resamples times.
    Vectorised in chunks to keep memory small.
    """
    rng = np.random.default_rng(seed)
    a, b = np.asarray(a, float), np.asarray(b, float)
    diffs = np.empty(n_resamples)
    chunk = 500
    for start in range(0, n_resamples, chunk):
        k = min(chunk, n_resamples - start)
        ma = a[rng.integers(0, len(a), (k, len(a)))].mean(axis=1)
        mb = b[rng.integers(0, len(b), (k, len(b)))].mean(axis=1)
        diffs[start:start + k] = mb - ma
    lo, hi = np.percentile(diffs, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return {"diff": b.mean() - a.mean(), "ci_low": lo, "ci_high": hi, "n_resamples": n_resamples}


def srm_check(observed_counts, expected_ratios=None, threshold=0.001):
    """
    Sample Ratio Mismatch check: chi-square goodness-of-fit of the observed
    assignment counts against the planned split (default: equal split).
    A p-value below `threshold` (commonly 0.001) signals a broken split.
    """
    observed = np.asarray(observed_counts, float)
    if expected_ratios is None:
        expected_ratios = np.ones(len(observed)) / len(observed)
    expected = observed.sum() * np.asarray(expected_ratios, float)
    chi2, p = stats.chisquare(observed, expected)
    return {"chi2": chi2, "p_value": p, "srm_detected": bool(p < threshold),
            "observed": observed.tolist(), "expected": expected.tolist()}


def required_sample_size_proportions(baseline_rate, mde_abs, alpha=0.05, power=0.8):
    """
    Sample size PER ARM to detect an absolute lift of `mde_abs` on a baseline
    conversion rate, two-sided test. Uses Cohen's h effect size (statsmodels).
    """
    h = proportion_effectsize(baseline_rate + mde_abs, baseline_rate)
    n = NormalIndPower().solve_power(effect_size=h, alpha=alpha, power=power, ratio=1.0,
                                     alternative="two-sided")
    return int(np.ceil(n))
