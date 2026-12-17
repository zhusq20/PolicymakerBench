"""Create small derived series from public UN Comtrade and 2007 survey tables."""

import argparse
import json
import re
import time
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup

HERE = Path(__file__).resolve().parent
API = "https://comtradeapi.un.org/public/v1/preview/C/A/HS"
SURVEY = "https://finance.sina.com.cn/news/2007/1114/1103.html"
# Approximate baskets of related HS chapters for each two-digit industry.
BASKETS = {
    13: "02 03 04 11 15 16 23",
    14: "17 18 19 20 21",
    15: "22",
    16: "24",
    17: "50 51 52 53 54 55 56 57 58 59 60 63",
    18: "61 62 64 65",
    19: "41 42 43 64",
    20: "44 45 46",
    21: "94",
    22: "47 48",
    23: "49",
    24: "95 96",
    25: "27",
    26: "28 29 31 32 33 34 35 36 37 38",
    27: "30",
    28: "54 55",
    29: "40",
    30: "39",
    31: "68 69 70",
    32: "72",
    33: "74 75 76 78 79 80 81",
    34: "73 82 83",
    35: "84",
    36: "84",
    37: "86 87 88 89",
    39: "85",
    40: "84 85",
    41: "90 91 92",
    42: "71 96",
}
SECTORS = [14, 17, 18, 22, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 39, 40, 41]
REGION = {
    "east": [11, 12, 13, 31, 32, 33, 35, 37, 44, 46],
    "central": [14, 34, 36, 41, 42, 43],
    "west": [15, 45, 50, 51, 52, 53, 54, 61, 62, 63, 64, 65],
    "northeast": [21, 22, 23],
}


def download(cache, t, k):
    raw = cache / f"{t}_{k}.json"
    if not raw.exists():
        for i in range(5):
            try:
                resp = requests.get(
                    API,
                    params=dict(
                        period=t,
                        reporterCode=k,
                        cmdCode="AG2",
                        partnerCode="0,156",
                        flowCode="M",
                        partner2Code=0,
                        customsCode="C00",
                        motCode=0,
                        maxRecords=500,
                    ),
                    timeout=60,
                )
                resp.raise_for_status()
                assert 150 < len(resp.json()["data"]) < 500
                raw.write_bytes(resp.content)
                time.sleep(4)
                break
            except (requests.RequestException, ValueError, AssertionError):
                if i == 4:
                    raise
                time.sleep(8 * (i + 1))
    data = pd.DataFrame(json.loads(raw.read_bytes())["data"])
    assert (
        150 < len(data) < 500
        and data.refYear.eq(t).all()
        and data.reporterCode.eq(k).all()
    )
    assert data.flowCode.eq("M").all() and data.partner2Code.eq(0).all()
    assert data.customsCode.eq("C00").all() and data.motCode.eq(0).all()
    p = data.pivot(index="cmdCode", columns="partnerCode", values="primaryValue")
    assert (p[0] >= p[156].fillna(0)).all()
    return p[0] - p[156].fillna(0)


def trade(cache):
    out = []
    for t in range(1998, 2009):
        vals = download(cache, t, 842) + download(cache, t, 392)
        for industry, basket in BASKETS.items():
            v = vals.loc[basket.split()]
            assert v.notna().all() and v.sum() > 0
            out.append(dict(industry=industry, year=t, value=v.sum()))
    frame = pd.DataFrame(out)
    frame["growth"] = np.log(frame.value / frame.groupby("industry").value.shift())
    return frame[frame.year >= 1999].drop(columns="value")


def survey(cache):
    source = cache / "2007.htm"
    if not source.exists():
        r = requests.get(SURVEY, timeout=45)
        r.raise_for_status()
        source.write_bytes(r.content)
    soup = BeautifulSoup(
        source.read_bytes().decode("gb18030", errors="replace"), "html.parser"
    )

    def rows(index, title):
        tab = soup.select("table")[index]

        def text(x):
            return re.sub(r"\s+", "", x.get_text())

        assert title in text(tab.find_previous("p"))
        return [[text(e) for e in tr.select("td")] for tr in tab.select("tr")]

    orders = rows(32, "下期订货")[-19:]
    use = rows(46, "产能利用率")[-19:]
    export = rows(38, "出口增长")[-19:]
    output = []
    for k, a, b, c in zip(SECTORS, orders, use, export, strict=True):
        assert a[0] == b[0] == c[0]
        assert abs(float(a[1]) - float(a[3]) - float(a[4])) < 0.15
        output.append(
            dict(
                industry=k,
                order_balance=float(a[4]),
                utilization=float(b[4]),
                export_balance=float(c[-1]),
            )
        )
    assert orders[15][0] == "交通运输设备制造业" and orders[15][4] == "46.8"
    # The survey pools food and beverages.
    output.append(dict(output[0], industry=15))
    areas = rows(33, "下期从业人数")[4:8]
    assert [a[0][:2] for a in areas] == ["东部", "中部", "西部", "东北"]
    regions = [
        dict(region=k, jobs_balance=float(a[4]))
        for k, a in zip(REGION, areas, strict=True)
    ]
    return pd.DataFrame(output).sort_values("industry"), pd.DataFrame(regions)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cache", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    args.cache.mkdir(exist_ok=True, parents=True)
    args.out.mkdir(exist_ok=True, parents=True)
    ind, regions = survey(args.cache)
    for name, d in [
        ("industry", ind),
        ("regions", regions),
        ("trade", trade(args.cache)),
    ]:
        d.to_csv(args.out / f"{name}.csv", index=False, float_format="%.10g")
