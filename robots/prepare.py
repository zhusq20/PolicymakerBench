"""Extract only firm operating variables. No names, contact information or individual workers."""

import argparse
import hashlib
import os
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd
import requests

HERE = Path(__file__).resolve().parent
DATA_URL = "https://data.mendeley.com/public-api/datasets/vgnzgft54m/files/1b141e55-ba36-416e-89a0-10c2cc5cf1a1/file_downloaded"
SHA = "f857622057b16bfc9f77adf1997ed665d55399de241f72a96f42522d34c40dea"
COLUMNS = "firmid year industry_2 startyear labor1 labor2 output salesoutput exportdelivery srobot srobotvalue srobot8 robot1".split()
PPI = pd.read_csv(HERE / "ppi.csv", index_col=0)
PPI.columns = PPI.columns.astype(int)
MFG = set(PPI.index) - {0}


def check(file):
    h = hashlib.sha256()
    with file.open("rb") as f:
        for part in iter(lambda: f.read(1024**2), b""):
            h.update(part)
    if h.hexdigest() != SHA:
        raise ValueError("Unexpected main_data.dta; check file and version")


def source(file):
    if file.exists():
        check(file)
        return
    file.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=file.parent) as folder:
        tmp = Path(folder) / "download"
        meta = requests.get(DATA_URL, timeout=60)
        meta.raise_for_status()
        with (
            requests.get(meta.json()["url"], stream=True, timeout=180) as resp,
            tmp.open("wb") as f,
        ):
            resp.raise_for_status()
            for block in resp.iter_content(1024**2):
                f.write(block)
        check(tmp)
        os.replace(tmp, file)


def inflation(k, base, end):
    # Apply a fixed pre-event basket. Use national PPI across pre-2003 classifications.
    return (PPI.loc[k if base >= 2003 else 0, base + 1 : end] / 100).prod()


def first_records(data, measure):
    occurred = data[measure].gt(0)
    return data[occurred & (occurred.groupby(data.firmid).cumsum() == 1)]


def present(row):
    return row is not None and row.labor > 0 and row.output > 0


def history(obs, prev, year, k):
    trend = (
        np.log(obs.output / prev.output / inflation(k, year - 1, year))
        if present(prev)
        else np.nan
    )
    labor_trend = (
        np.log(obs.labor / prev.labor)
        if prev is not None and prev.labor > 0
        else np.nan
    )
    return dict(
        base_n=int(obs.labor),
        industry=k,
        age=year - obs.startyear if 0 <= year - obs.startyear < 150 else np.nan,
        rel_productivity=obs.rel_productivity,
        export_share=obs.exportdelivery / obs.output,
        sold_share=obs.salesoutput / obs.output,
        output_trend=trend,
        jobs_trend=labor_trend,
    )


def build(d, folder):
    d = d.sort_values(["firmid", "year"]).reset_index(drop=True)
    assert not d.duplicated(["firmid", "year"]).any() and (d.firmid != "").all()
    assert d.srobot.gt(0).equals(d.srobotvalue.gt(0))
    assert d.year.max() == 2013 and d.year.min() == 2000
    d["labor"] = d.labor1.where(d.year.ne(2003), d.labor2)
    # Cross-sectional position in the same pre-event year and industry, without future outcomes.
    valid = d.labor.gt(0) & d.output.gt(0)
    lp = np.log(d.output.where(valid) / d.labor.where(valid))
    d["rel_productivity"] = lp - lp.groupby([d.year, d.industry_2]).transform("median")
    targets, inputs, counts = [], [], []
    for measure in ["srobot", "srobot8"]:
        events = first_records(d, measure)
        mfg = events[events.industry_2.isin(MFG)]
        used = d[d.firmid.isin(mfg.firmid)]
        rows = {(r.firmid, r.year): r for r in used.itertuples()}
        for t in range(2000, 2014):
            group = mfg[mfg.year.eq(t)]
            for spec, start, h in [
                ("prior", -1, 1),
                ("after", 0, 1),
                ("long", -1, 3),
                ("five", -1, 5),
            ]:
                if measure == "srobot8" and spec != "prior":
                    continue
                base, end = t + start, t + h
                count = dict(
                    measure=measure,
                    spec=spec,
                    t=t,
                    first=int((events.year == t).sum()),
                    manufacturing=len(group),
                    base_seen=0,
                    eligible=0,
                    followed=0,
                    scored=0,
                )
                for e in group.itertuples():
                    pre = rows.get((e.firmid, t - 1))
                    if pre is None or pre.industry_2 not in MFG:
                        continue
                    count["base_seen"] += 1
                    b = rows.get((e.firmid, base))
                    if not present(b) or base > 2010:
                        continue
                    count["eligible"] += 1
                    k = int(b.industry_2)
                    key = dict(
                        case=hashlib.sha256(
                            ("robot01/" + e.firmid).encode()
                        ).hexdigest()[:12],
                        measure=measure,
                        spec=spec,
                        t=t,
                        base=base,
                        end=end,
                    )
                    features = history(b, rows.get((e.firmid, base - 1)), base, k)
                    features.update(
                        units=getattr(e, measure),
                        value=e.srobotvalue if measure == "srobot" else np.nan,
                        prior_clean=int(pre.robot1 == 0),
                    )
                    inputs.append(dict(**key, **features))
                    a = rows.get((e.firmid, end))
                    if a is None:
                        continue
                    count["followed"] += 1
                    if not present(a) or end > 2010:
                        continue
                    count["scored"] += 1
                    nominal = a.output / b.output
                    targets.append(
                        dict(
                            **key,
                            end_n=int(a.labor),
                            q_ratio=nominal / inflation(k, base, end),
                            nominal_ratio=nominal,
                            national_ratio=nominal / inflation(0, base, end),
                        )
                    )
                counts.append(count)
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in [
        ("cases", inputs),
        ("observations", targets),
        ("coverage", counts),
    ]:
        df = pd.DataFrame(rows)
        if name != "coverage":
            assert not df.duplicated(["measure", "spec", "case"]).any()
            df = df.sort_values(["measure", "spec", "t", "case"])
        df.to_csv(folder / (name + ".csv"), index=False, float_format="%.12g")
    print(
        f"{len(d)} records, {d.firmid.nunique()} firms, {len(targets)} observed firm-window pairs"
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "raw",
        type=Path,
        help="Cache path for main_data.dta (1.69 GB), outside the repository",
    )
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    source(args.raw)
    build(
        pd.read_stata(args.raw, columns=COLUMNS, convert_categoricals=False),
        args.output,
    )
