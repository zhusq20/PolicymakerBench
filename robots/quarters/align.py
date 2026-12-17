"""Retrospective linkage only. Simulators never import the event file."""

import sys
from pathlib import Path
import pandas as pd
from model import DATA, write


def link(folder):
    e = pd.read_csv(DATA / "events.csv", dtype={"time": str})
    q = pd.read_csv(folder / "panel.csv").sort_values(["firm", "quarter"])
    q["delta_staff"] = q.groupby("firm").staff.diff()
    alerts = pd.read_csv(folder / "warnings.csv")
    forecasts = pd.read_csv(folder / "direction_forecasts.csv")
    q = q.merge(
        alerts.rename(columns={"date": "warning_date", "flag": "both_down_prev"})[
            ["firm", "target", "warning_date", "both_down_prev"]
        ],
        left_on=["firm", "quarter"],
        right_on=["firm", "target"],
        how="left",
        validate="one_to_one",
    ).drop(columns="target")
    q = q.merge(
        forecasts.loc[
            forecasts.h.eq(1), ["firm", "target", "date", "decision", "staff"]
        ].rename(columns={"date": "forecast_date", "staff": "simulated_staff"}),
        left_on=["firm", "quarter"],
        right_on=["firm", "target"],
        how="left",
        validate="one_to_one",
    ).drop(columns="target")
    assert e.event_id.is_unique
    carry = pd.read_csv(folder / "carry_forecasts.csv")
    q = q.merge(
        carry.loc[
            carry["mode"] == "carry", ["firm", "target", "hires", "quits", "releases"]
        ].rename(
            columns={
                "hires": "sim_hires",
                "quits": "sim_exits",
                "releases": "sim_releases",
            }
        ),
        left_on=["firm", "quarter"],
        right_on=["firm", "target"],
        how="left",
        validate="one_to_one",
    ).drop(columns="target")
    rows = []
    for r in e.to_dict("records"):
        if r["precision"] in ("year", "publication"):
            continue
        event = pd.Period(r["time"], freq="Q")
        for shift in [-1, 0, 1]:
            rows.append({**r, "relative_quarter": shift, "quarter": str(event + shift)})
    a = pd.DataFrame(rows).merge(
        q, on=["quarter", "firm"], validate="many_to_one", how="left"
    )
    assert a.id.notna().all()
    # Determine timing relative to the start of the reported interval, never infer a date within it.
    starts = [
        pd.Period(t, freq={"quarter": "Q", "month": "M", "day": "D"}[prec]).start_time
        for t, prec in zip(a.time, a.precision)
    ]
    a["warning_known_before_event_window"] = (
        pd.to_datetime(a.warning_date) < pd.Series(starts)
    ).astype("boolean")
    a.loc[a.warning_date.isna(), "warning_known_before_event_window"] = pd.NA
    write(a, folder / "event_windows.csv")


if __name__ == "__main__":
    link(Path(sys.argv[1]))
