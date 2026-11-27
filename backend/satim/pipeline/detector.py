"""Statistical detector B1 — past-only reference + tail-probability "surprise" signals.

For every merchant-day *d* the detector builds a reference ("normal") from that merchant's own
**past, uncontaminated** days only, then asks: how unlikely is today if the merchant behaved
normally? Each signal returns ``s = -log10(p)`` (s = 3 means a 1-in-1,000 day), so all signals
share one scale and ``S = max_k s_k`` is comparable across merchants of any size.

Days are processed in chronological order because a day that looks abnormal (``S`` at or above
``exclude_if_surprise_at_least``) is kept *out* of the reference used for later days. That stops
an 8-day drop from becoming "normal" by day 5 (experiment E4). Because exclusion depends only on
``S`` (not on the alert threshold ``S*``), the detector output is independent of ``S*`` and the
threshold can be calibrated afterwards without re-running it.

Nothing here uses labels. See ``docs/model-architecture.md`` for the formulas.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

LN10 = math.log(10.0)

# Tie-break order when two signals have the same surprise (most specific first).
SIGNALS: tuple[str, ...] = (
    "S4_interruption",
    "S1_drop",
    "S1_sustained_drop",
    "S3_decline",
    "S6_reversal",
    "S2_amount",
    "S2_volume",
    "S5_mix",
)
SIGNAL_LABELS: dict[str, str] = {
    "S1_drop": "Activity drop",
    "S1_sustained_drop": "Sustained activity drop",
    "S2_volume": "Unusual surge in activity",
    "S2_amount": "Unusually high payment amounts",
    "S3_decline": "Spike in declined payments",
    "S4_interruption": "Activity interruption",
    "S5_mix": "Unusual payment-channel mix",
    "S6_reversal": "Rise in cancellations and refunds",
    "none": "No unusual activity",
}

# Reference used for a merchant-day, most specific first (spec #9). "none": the network itself has
# fewer than reference.min_network_days, so the day is not scored.
BASELINE_SOURCES: tuple[str, ...] = (
    "own",
    "peer_category_channel",
    "peer_category",
    "network",
    "none",
)

# What to do when the whole network drops together (net_ratio < network.holiday_ratio_threshold):
# "suppress" scales the drop expectation (client answer: a network-wide holiday drop is normal),
# "flag" judges each merchant against its usual level, so the drop is flagged.
HOLIDAY_POLICIES: tuple[str, ...] = ("suppress", "flag")

OUTPUT_COLUMNS: tuple[str, ...] = (
    "age_days",
    "n_ref_days",
    "baseline_source",
    "w_dow",
    "lambda_expected",
    "lambda_adjusted",
    "net_ratio",
    "count_family",
    "r0_decline",
    "r0_reversal",
    "amt_ref_median",
    "amt_ref_sigma",
    "amt_z",
    "window_n",
    "window_lambda",
    *[f"s_{s}" for s in SIGNALS],
    "surprise_raw",
    "surprise",
    "signal_type",
    "in_reference",
)


# --------------------------------------------------------------------------- tail probabilities
def _s(log_p: float, cap: float) -> float:
    """Natural-log tail probability -> surprise -log10(p), clipped to [0, cap]."""
    if not np.isfinite(log_p):
        return cap if log_p < 0 else 0.0
    return float(min(max(-log_p / LN10, 0.0), cap))


def count_lower_tail(n: int, lam: float, phi: float) -> float:
    """log P(N <= n) under Poisson(lam) or NB with dispersion phi = var/mean > 1."""
    if lam <= 0:
        return 0.0
    if phi > 1.0:
        r = lam / (phi - 1.0)
        return float(stats.nbinom.logcdf(n, r, r / (r + lam)))
    return float(stats.poisson.logcdf(n, lam))


def count_upper_tail(n: int, lam: float, phi: float) -> float:
    """log P(N >= n)."""
    if n <= 0 or lam <= 0:
        return 0.0 if n <= 0 else -np.inf
    if phi > 1.0:
        r = lam / (phi - 1.0)
        return float(stats.nbinom.logsf(n - 1, r, r / (r + lam)))
    return float(stats.poisson.logsf(n - 1, lam))


def binomial_upper_tail(k: int, n: int, p0: float) -> float:
    """log P(K >= k | n, p0)."""
    if k <= 0 or n <= 0:
        return 0.0
    return float(stats.binom.logsf(k - 1, n, p0))


def chi2_mix_tail(observed: np.ndarray, probs: np.ndarray, min_expected: float) -> float:
    """log p of a chi-square goodness-of-fit test; low-expectation cells are pooled."""
    n = observed.sum()
    expected = n * probs
    small = expected < min_expected
    if small.any():
        observed = np.append(observed[~small], observed[small].sum())
        expected = np.append(expected[~small], expected[small].sum())
        keep = expected > 0
        observed, expected = observed[keep], expected[keep]
    dof = len(observed) - 1
    if dof < 1:
        return 0.0
    stat = float(((observed - expected) ** 2 / expected).sum())
    return float(stats.chi2.logsf(stat, dof))


# --------------------------------------------------------------------------- reference state
@dataclass
class _NetworkState:
    """Expanding network statistics over clean (in-reference) merchant-days."""

    sum_n_by_dow: np.ndarray = field(default_factory=lambda: np.zeros(7))
    rows_by_dow: np.ndarray = field(default_factory=lambda: np.zeros(7))
    days_by_dow: list[set] = field(default_factory=lambda: [set() for _ in range(7)])
    days: set = field(default_factory=set)
    sum_tx: float = 0.0
    sum_declined: float = 0.0
    sum_reversal: float = 0.0

    def add(self, day: pd.Timestamp, dow: int, n: int, declined: int, reversal: int) -> None:
        self.sum_n_by_dow[dow] += n
        self.rows_by_dow[dow] += 1
        self.days_by_dow[dow].add(day)
        self.days.add(day)
        self.sum_tx += n
        self.sum_declined += declined
        self.sum_reversal += reversal

    def weekday_factors(self, shrink_k: float) -> np.ndarray:
        rows = self.rows_by_dow.sum()
        if rows == 0:
            return np.ones(7)
        overall = self.sum_n_by_dow.sum() / rows
        if overall <= 0:
            return np.ones(7)
        with np.errstate(invalid="ignore", divide="ignore"):
            raw = np.where(
                self.rows_by_dow > 0, self.sum_n_by_dow / self.rows_by_dow / overall, 1.0
            )
        weeks = np.array([len(s) for s in self.days_by_dow], dtype=float)
        return (weeks * raw + shrink_k) / (weeks + shrink_k)

    def rate(self, numerator: float, fallback: float) -> float:
        return numerator / self.sum_tx if self.sum_tx > 0 else fallback


def _cold_start_prior(
    merchant: str,
    category: dict[str, str | None],
    dominant: dict[str, int | None],
    own_level: dict[str, float],
    established: set[str],
    net_level: float,
    min_peers: int,
) -> tuple[float, str]:
    """Prior level for a merchant with too little own history (spec #9).

    Peers are other *established* merchants (>= reference.min_own_days of clean past days):
    same category and same dominant channel, else same category, else the whole network. Every
    input is built from days before the one being scored, so there is no look-ahead. A merchant
    with no past day has no dominant channel yet and skips the first level.
    """
    cat, dom = category.get(merchant), dominant.get(merchant)
    if cat is not None:
        same_cat = [p for p in established if p != merchant and category.get(p) == cat]
        if dom is not None:
            cc = [own_level[p] for p in same_cat if dominant.get(p) == dom]
            if len(cc) >= min_peers:
                return float(np.median(cc)), "peer_category_channel"
        if len(same_cat) >= min_peers:
            return float(np.median([own_level[p] for p in same_cat])), "peer_category"
    return net_level, "network"


# --------------------------------------------------------------------------- main loop
def run_detector(daily: pd.DataFrame, cfg: dict[str, Any], channels: list[str]) -> pd.DataFrame:
    """Score every grid row. ``daily`` comes from :func:`features.build_daily` (+ calendar)."""
    ref_cfg, cnt_cfg = cfg["reference"], cfg["count_model"]
    cs_cfg, net_cfg, sig_cfg = cfg["cold_start"], cfg["network"], cfg["signals"]
    policy = cfg["systemic"]["holiday_policy"]
    if policy not in HOLIDAY_POLICIES:
        raise ValueError(
            f"systemic.holiday_policy must be one of {HOLIDAY_POLICIES}, got {policy!r}"
        )
    suppress_network_drops = policy == "suppress"
    enabled = set(sig_cfg["enabled"])
    unknown = enabled - set(SIGNALS)
    if unknown:
        raise ValueError(f"unknown signals in detection.yaml: {sorted(unknown)}")
    cap = float(sig_cfg["max_surprise"])
    trailing = ref_cfg["window"] == "trailing"
    if ref_cfg["window"] not in ("expanding", "trailing"):
        raise ValueError(f"reference.window must be expanding|trailing, got {ref_cfg['window']!r}")

    df = daily.sort_values(["day", "merchant_id"]).reset_index(drop=True)
    n_rows = len(df)
    ch_cols = [f"ch_{c}" for c in channels]

    # column arrays for fast access
    day_a = df["day"].to_numpy()
    dow_a = df["day"].dt.day_of_week.to_numpy()
    mid_a = df["merchant_id"].to_numpy()
    n_a = df["n_tx"].to_numpy()
    dec_a = df["n_declined"].to_numpy()
    rev_a = df["n_reversal"].to_numpy()
    nav_a = df["n_amt_valid"].to_numpy()
    lam_a = df["log_amt_median"].to_numpy()
    lsum_a = df["log_amt_sum"].to_numpy()
    lss_a = df["log_amt_sumsq"].to_numpy()
    ch_a = df[ch_cols].to_numpy(dtype=float)
    first_day = df.groupby("merchant_id")["day"].transform("min").to_numpy()
    min_peers = int(cs_cfg["min_peers"])
    if min_peers < 1:
        raise ValueError(f"cold_start.min_peers must be >= 1, got {min_peers}")
    # category is a static merchant attribute (merchant table); without it peers are skipped
    category: dict[str, str | None] = {}
    if "category" in df.columns:
        for m, c in df.groupby("merchant_id")["category"].first().items():
            category[m] = c if isinstance(c, str) and c else None

    out: dict[str, np.ndarray] = {
        "age_days": ((day_a - first_day) / np.timedelta64(1, "D")).astype(int),
        "n_ref_days": np.zeros(n_rows, dtype=int),
        "baseline_source": np.full(n_rows, "none", dtype=object),
        "w_dow": np.ones(n_rows),
        "lambda_expected": np.full(n_rows, np.nan),
        "lambda_adjusted": np.full(n_rows, np.nan),
        "net_ratio": np.ones(n_rows),
        "count_family": np.full(n_rows, "poisson", dtype=object),
        "r0_decline": np.full(n_rows, np.nan),
        "r0_reversal": np.full(n_rows, np.nan),
        "amt_ref_median": np.full(n_rows, np.nan),
        "amt_ref_sigma": np.full(n_rows, np.nan),
        "amt_z": np.full(n_rows, np.nan),
        "window_n": np.full(n_rows, np.nan),
        "window_lambda": np.full(n_rows, np.nan),
        **{f"s_{s}": np.zeros(n_rows) for s in SIGNALS},
        "surprise_raw": np.zeros(n_rows),
        "surprise": np.zeros(n_rows),
        "signal_type": np.full(n_rows, "none", dtype=object),
        "in_reference": np.ones(n_rows, dtype=bool),
    }

    net = _NetworkState()
    history: dict[str, list[int]] = defaultdict(list)  # merchant -> clean past row indices
    recent: dict[str, list[int]] = defaultdict(list)  # merchant -> all scored past rows
    window = int(sig_cfg["sustained_window_days"])

    for day in np.unique(day_a):
        rows = np.flatnonzero(day_a == day)
        dow = int(dow_a[rows[0]])
        if len(net.days) < ref_cfg["min_network_days"]:
            for i in rows:  # no reference yet: score 0, day enters the reference
                _commit(i, history, net, mid_a, day_a, dow_a, n_a, dec_a, rev_a)
            continue

        w = net.weekday_factors(ref_cfg["weekday_shrink_k"])
        r_net_dec = net.rate(net.sum_declined, 0.03)
        r_net_rev = net.rate(net.sum_reversal, 0.04)

        # per-merchant window + deseasonalised level
        hist_rows: dict[str, np.ndarray] = {}
        own_level: dict[str, float] = {}
        horizon = day - np.timedelta64(ref_cfg["trailing_days"], "D")
        for i in rows:
            h = np.asarray(history[mid_a[i]], dtype=int)
            if trailing and len(h):
                h = h[day_a[h] >= horizon]
            hist_rows[mid_a[i]] = h
            if len(h):
                own_level[mid_a[i]] = float(np.mean(n_a[h] / w[dow_a[h]]))
        net_level = float(np.median(list(own_level.values()))) if own_level else 0.0
        # past-only peer inputs: established merchants and each merchant's dominant channel
        established = {
            mid_a[i] for i in rows if len(hist_rows[mid_a[i]]) >= ref_cfg["min_own_days"]
        }
        dominant: dict[str, int | None] = {
            mid_a[i]: (
                int(np.argmax(ch_a[hist_rows[mid_a[i]]].sum(axis=0)))
                if len(hist_rows[mid_a[i]])
                else None
            )
            for i in rows
        }

        lam_day = np.full(len(rows), np.nan)
        for j, i in enumerate(rows):
            m = mid_a[i]
            h = hist_rows[m]
            n_own = len(h)
            out["n_ref_days"][i] = n_own
            out["w_dow"][i] = w[dow]
            base_own = own_level.get(m, 0.0)
            if n_own >= ref_cfg["min_own_days"]:
                base, source = base_own, "own"
            else:
                prior, source = _cold_start_prior(
                    m, category, dominant, own_level, established, net_level, min_peers
                )
                k = cs_cfg["shrink_k"]
                base = (n_own * base_own + k * prior) / (n_own + k)
            lam = base * w[dow]
            out["baseline_source"][i] = source
            out["lambda_expected"][i] = lam
            lam_day[j] = lam

            if cnt_cfg["family"] == "auto" and n_own >= cnt_cfg["nb_min_days"] and base_own > 0:
                deseason = n_a[h] / w[dow_a[h]]
                phi = float(np.var(deseason, ddof=1) / base_own)
                if phi > cnt_cfg["nb_dispersion_threshold"]:
                    out["count_family"][i] = f"nb({phi:.2f})"

            tx_past = float(n_a[h].sum()) if n_own else 0.0
            a_d, a_r = sig_cfg["decline_shrink_alpha"], sig_cfg["reversal_shrink_alpha"]
            out["r0_decline"][i] = ((dec_a[h].sum() if n_own else 0) + a_d * r_net_dec) / (
                tx_past + a_d
            )
            out["r0_reversal"][i] = ((rev_a[h].sum() if n_own else 0) + a_r * r_net_rev) / (
                tx_past + a_r
            )

            ok = (
                h[(nav_a[h] >= sig_cfg["amount_min_valid_tx"]) & np.isfinite(lam_a[h])]
                if n_own
                else h
            )
            if len(ok) >= sig_cfg["amount_min_ref_days"]:
                # centre: median of past daily log-medians; sigma: pooled within-day log-amount sd
                within_ss = float((lss_a[ok] - lsum_a[ok] ** 2 / nav_a[ok]).sum())
                out["amt_ref_median"][i] = math.exp(float(np.median(lam_a[ok])))
                out["amt_ref_sigma"][i] = math.sqrt(within_ss / float((nav_a[ok] - 1).sum()))

        # network context (§P5.5): whole-network shifts (holidays) scale the drop expectation
        own_mask = np.array([out["baseline_source"][i] == "own" for i in rows])
        ratio = 1.0
        if own_mask.sum() >= net_cfg["min_merchants"]:
            ratio = float(np.median(n_a[rows][own_mask] / np.maximum(lam_day[own_mask], 1e-9)))
        for j, i in enumerate(rows):
            out["net_ratio"][i] = ratio
            network_drop = ratio < net_cfg["holiday_ratio_threshold"]
            adj = lam_day[j] * ratio if suppress_network_drops and network_drop else lam_day[j]
            out["lambda_adjusted"][i] = adj

        # sustained drop: today plus the previous (window - 1) consecutive scored days
        one_day = np.timedelta64(1, "D")
        for i in rows:
            prev = [
                r for r in recent[mid_a[i]][-(window - 1) :] if day - day_a[r] < window * one_day
            ]
            if window > 1 and len(prev) == window - 1:
                out["window_n"][i] = n_a[prev].sum() + n_a[i]
                out["window_lambda"][i] = (
                    out["lambda_adjusted"][prev].sum() + out["lambda_adjusted"][i]
                )

        # signals
        for i in rows:
            m = mid_a[i]
            _score_row(
                i,
                out,
                sig_cfg,
                enabled,
                cap,
                n_a,
                dec_a,
                rev_a,
                nav_a,
                lam_a,
                ch_a,
                hist_rows[m],
                ref_cfg["min_own_days"],
            )
            recent[m].append(i)
            raw = max(out[f"s_{s}"][i] for s in SIGNALS)
            out["surprise_raw"][i] = raw
            if raw > 0:
                out["signal_type"][i] = max(
                    SIGNALS, key=lambda s, i=i: (out[f"s_{s}"][i], -SIGNALS.index(s))
                )
            factor = (
                cs_cfg["early_days_factor"] if out["age_days"][i] < cs_cfg["early_days"] else 1.0
            )
            out["surprise"][i] = raw * factor
            contaminated = (
                ref_cfg["exclude_contaminated"] and raw >= ref_cfg["exclude_if_surprise_at_least"]
            )
            out["in_reference"][i] = not contaminated

        for i in rows:
            if out["in_reference"][i]:
                _commit(i, history, net, mid_a, day_a, dow_a, n_a, dec_a, rev_a)

    result = df.copy()
    for col in OUTPUT_COLUMNS:
        result[col] = out[col]
    return result


def _commit(i, history, net, mid_a, day_a, dow_a, n_a, dec_a, rev_a) -> None:
    history[mid_a[i]].append(i)
    net.add(day_a[i], int(dow_a[i]), int(n_a[i]), int(dec_a[i]), int(rev_a[i]))


def _score_row(
    i, out, sig_cfg, enabled, cap, n_a, dec_a, rev_a, nav_a, lam_a, ch_a, h, min_own
) -> None:
    n = int(n_a[i])
    lam, adj = out["lambda_expected"][i], out["lambda_adjusted"][i]
    fam = out["count_family"][i]
    phi = float(fam[3:-1]) if fam.startswith("nb(") else 1.0
    s: dict[str, float] = {}

    if n == 0 and adj >= sig_cfg["interruption_min_lambda"]:
        s["S4_interruption"] = _s(count_lower_tail(0, adj, phi), cap)
    else:
        s["S1_drop"] = _s(count_lower_tail(n, adj, phi), cap)
    s["S2_volume"] = _s(count_upper_tail(n, lam, phi), cap)
    s["S3_decline"] = _s(binomial_upper_tail(int(dec_a[i]), n, out["r0_decline"][i]), cap)
    s["S6_reversal"] = _s(binomial_upper_tail(int(rev_a[i]), n, out["r0_reversal"][i]), cap)

    # sustained drop only counts when today alone is already somewhat low (p <= 10^-min), so a
    # recovered day is not flagged just because the window still holds earlier silent days
    wn, wl = out["window_n"][i], out["window_lambda"][i]
    today = s.get("S1_drop", s.get("S4_interruption", 0.0))
    if np.isfinite(wl) and today >= sig_cfg["sustained_min_today_surprise"]:
        s["S1_sustained_drop"] = _s(count_lower_tail(int(wn), wl, phi), cap)

    # amount: today's median log-amount vs reference, with the median's sampling error
    # (SE ~ 1.2533 * sigma / sqrt(m)): a 4-payment day needs more evidence than a 40-payment day
    center_med, sigma = out["amt_ref_median"][i], out["amt_ref_sigma"][i]
    m_valid = nav_a[i]
    if (
        np.isfinite(center_med)
        and m_valid >= sig_cfg["amount_min_valid_tx"]
        and np.isfinite(lam_a[i])
    ):
        se = math.sqrt((1.2533 * sigma) ** 2 / m_valid + sig_cfg["amount_min_spread"] ** 2)
        z = (lam_a[i] - math.log(center_med)) / se
        out["amt_z"][i] = z
        s["S2_amount"] = _s(float(stats.norm.logsf(z)), cap)

    if len(h) >= min_own and n >= sig_cfg["mix_min_tx"]:
        past = ch_a[h].sum(axis=0) + 0.5
        s["S5_mix"] = _s(
            chi2_mix_tail(ch_a[i], past / past.sum(), sig_cfg["mix_min_expected"]), cap
        )

    for name, value in s.items():
        if name in enabled:
            out[f"s_{name}"][i] = value
