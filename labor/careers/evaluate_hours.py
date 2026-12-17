"""Temporal comparison of direct weekly forecasts and the hours/rate split."""

import numpy as np
from threadpoolctl import threadpool_limits

from fit import band, train
from hours import Forecast, job_hours, outcomes, sample, weights
from survey import load, write
from validate import predict


def dollars(r):
    """Symmetric accounting of old minus new pay at January 2018 prices."""
    h, k = r.old_hours, r.new_hours
    a, b = r.old_rate, r.new_rate
    return ((h - k) * (a + b) / 2, (a - b) * (h + k) / 2, (r.old - h * a) - (r.new - k * b))


def decomposition(rows):
    paired = [r for r in rows if r.old_hours and r.new_hours]
    groups = {
        "reported": paired,
        "no_extras": [
            r
            for r in paired
            if r.old_extras == r.new_extras == 2 and not r.topcoded and not r.rate_topcoded
        ],
        "one_job": [r for r in paired if r.jobs == 1],
        "changed": [r for r in paired if r.moved],
        "same": [r for r in paired if not r.moved],
    }
    for group, subset in groups.items():
        losses = [r for r in subset if r.ratio <= 0.8]
        for label, people in (("everyone", subset), ("weekly_loss", losses)):
            values = []
            for r in people:
                hours = r.new_hours <= 0.8 * r.old_hours
                rate = r.hourly_ratio <= 0.8
                values.append(
                    [
                        r.ratio <= 0.8,
                        hours,
                        rate,
                        hours and rate,
                        not (hours or rate),
                        r.old - r.new,
                        *dollars(r),
                    ]
                )
            yield [group, label, len(people), *np.average(values, axis=0, weights=weights(people))]


def coverage(rows):
    for year in ["all", *sorted({r.survey for r in rows})]:
        group = [r for r in rows if year == "all" or r.survey == year]
        known = [r for r in group if r.old_hours]
        yield [
            year,
            len(group),
            len(known),
            sum(bool(r.current_hours) for r in known),
            sum(bool(r.new_hours) for r in known),
            sum(bool(r.main_hours) for r in known),
            np.average([bool(r.old_hours) for r in group], weights=weights(group)),
        ]


def previous(rows, model):
    return np.array([sum(predict(r, model, "model")[1][:2]) for r in rows])


def previous_loss(test, model):
    # Use the same six wage representatives as the previous simulator.
    profile, _, _, wage, *_ = model

    def mean_loss(r):
        destinations, _ = predict(r, model, "model")
        total = 0.0
        for d, mass in enumerate(destinations, 1):
            p, ratio = wage[band(r.old), int(d != r.origin), r.gap, band(profile[d][1])]
            total += mass * sum(q * max(0.0, 1 - z) for q, z in zip(p, ratio))
        return total

    return np.array([mean_loss(r) for r in test])


def weekly_forecasts(test, model, prior):
    """Use the existing model only where the former work schedule is unknown."""
    known = np.array([r.old_hours is not None for r in test])
    result = {"previous": prior}
    forecasts = model.predict([r for r in test if r.old_hours])
    for name, scores in forecasts.items():
        if not name.startswith(("hours", "rate", "loss_")):
            result[name] = prior.copy()
            result[name][known] = scores
    return result, forecasts


def magnitude(test, prior, forecasts):
    known = np.array([bool(r.old_hours) for r in test])
    result = {"previous": prior}
    for name, scores in forecasts.items():
        if name.startswith("loss_"):
            k = name.removeprefix("loss_")
            result[k] = prior.copy()
            result[k][known] = scores
    return result


def components(test, mode, forecasts):
    rows = [r for r in test if r.old_hours]
    mask = np.array([bool(job_hours(r, mode)) for r in rows])
    observed = [r for r, keep in zip(rows, mask) if keep]
    w = weights(observed)
    _, hours, rate = outcomes(observed, mode).T
    for name, target in (("hours", hours), ("rate", rate)):
        for suffix in ("_raw", ""):
            p = forecasts[name + suffix][mask]
            yield [
                mode,
                name + suffix,
                len(p),
                np.average(target, weights=w),
                np.average(p, weights=w),
                np.average((target - p) ** 2, weights=w),
            ]


def groups(test, mode):
    known = np.array([bool(r.old_hours) for r in test])
    if mode == "reported":
        # This restricted check conditions on reporting hourly pay twice.
        yield "reported", np.array([bool(r.old_hours and r.new_hours) for r in test])
        return
    yield "old_hours", known
    if mode == "effective":
        yield "all", np.ones(len(test), dtype=bool)
        yield "old_under35", np.array([bool(r.old_hours and r.old_hours < 35) for r in test])
        yield "old_40", np.array([r.old_hours == 40 for r in test])
        yield "old_over40", np.array([bool(r.old_hours and r.old_hours > 40) for r in test])
        yield "old_35_39", np.array([bool(r.old_hours and 35 <= r.old_hours < 40) for r in test])
        yield "both_fulltime", np.array([bool(r.old_hours and r.old_ft and r.new_ft) for r in test])
        yield "one_job", np.array([bool(r.old_hours and r.jobs == 1) for r in test])
        yield (
            "uncapped",
            np.array([bool(r.old_hours and not (r.topcoded or r.rate_topcoded)) for r in test]),
        )


def scores(years, w, y, forecasts):
    for year in ["all", *np.unique(years)]:
        k = years == year if year != "all" else np.ones(len(y), dtype=bool)
        if not k.any():
            continue
        for name, p in forecasts.items():
            yield [
                year,
                name,
                int(k.sum()),
                np.average(y[k], weights=w[k]),
                np.average(p[k], weights=w[k]),
                np.average((p[k] - y[k]) ** 2, weights=w[k]),
            ]


CONTRASTS = (
    ("split", "previous"),
    ("direct", "previous"),
    ("split", "weekly"),
    ("split", "direct"),
    ("direct", "basic"),
    ("direct", "flags"),
    ("add_hours", "flags"),
    ("add_rate", "flags"),
    ("direct", "add_hours"),
    ("split_raw", "weekly_raw"),
    ("joint", "split"),
    ("joint", "direct"),
)


def paired(years, w, y, forecasts):
    """Paired, within-wave resampling of records, keeping survey weights and fits fixed."""
    rng = np.random.default_rng(20261217)
    delta = np.column_stack([(forecasts[a] - y) ** 2 - (forecasts[b] - y) ** 2 for a, b in CONTRASTS])
    strata = [np.flatnonzero(years == year) for year in np.unique(years)]
    draws = []
    for _ in range(40):
        ids = np.hstack([rng.choice(idx, (100, len(idx))) for idx in strata])
        counts = np.zeros((len(ids), len(w)))
        np.add.at(counts, (np.arange(len(ids))[:, None], ids), 1)
        draws.append((counts @ (w[:, None] * delta)) / (counts @ w)[:, None])
    lower, upper = np.quantile(np.vstack(draws), [0.025, 0.975], axis=0)
    diff = np.average(delta, axis=0, weights=w)
    for (a, b), d, lo, hi in zip(CONTRASTS, diff, lower, upper):
        yield [a, b, len(w), d, lo, hi]


def save(name, header, data):
    write(
        "hours_" + name,
        header,
        ([f"{x:.8f}" if isinstance(x, (float, np.floating)) else x for x in row] for row in data),
    )


def main():
    base, waves = load()
    training, test = sample(waves, True), sample(waves, False)
    original = train(base, waves)
    prior = previous(test, original)
    prior_loss = previous_loss(test, original)
    lost = np.array([max(0.0, 1 - r.ratio) for r in test])
    save(
        "coverage",
        "period year pairs old_hours effective_pairs reported_pairs main_pairs old_share",
        (
            [period, *row]
            for period, subset in (("fit", training), ("test", test))
            for row in coverage(subset)
        ),
    )
    save(
        "dollars",
        "subset population n weekly_loss hours_loss rate_loss both neither "
        "weekly_usd hours_usd rate_usd residual_usd",
        decomposition(test),
    )
    years = np.array([r.survey for r in test])
    y = np.array([r.ratio <= 0.8 for r in test])
    w = weights(test)
    table, comparisons, parts, amounts = [], [], [], []
    for mode in ("effective", "main", "reported"):
        model = Forecast(training, mode)
        forecasts, raw = weekly_forecasts(test, model, prior)
        parts.extend(components(test, mode, raw))
        loss = magnitude(test, prior_loss, raw)
        for group, mask in groups(test, mode):
            args = years[mask], w[mask], y[mask], {k: v[mask] for k, v in forecasts.items()}
            table.extend(
                [mode, group, *row]
                for row in scores(*args)
                if row[0] == "all" or group in ("all", "old_hours", "reported")
            )
            if group in ("all", "old_hours", "reported"):
                comparisons.extend([mode, group, *row] for row in paired(*args))
                subset = {k: v[mask] for k, v in loss.items()}
                for year, name, n, obs, pred, mse in scores(years[mask], w[mask], lost[mask], subset):
                    amounts.append([mode, group, year, name, n, obs, pred, np.sqrt(mse)])
    save("magnitude", "mode subset survey method n observed predicted rmse", amounts)
    save("scores", "mode subset survey method n observed predicted brier", table)
    save("paired", "mode subset method reference n brier_difference lo95 hi95", comparisons)
    save("components", "mode component n observed predicted brier", parts)


if __name__ == "__main__":
    with threadpool_limits(limits=1):
        main()
