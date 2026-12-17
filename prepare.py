"""Build non-identifying aggregate data from US CPS January public-use files."""

from collections import defaultdict
import csv
from io import TextIOWrapper
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys
from urllib.request import urlopen
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
FILES = {
    2018: "1700df5e46e211fdfcc67d2b163124136e74d04874aa043014f2040a9e63f9e0",
    2020: "9575d48ce5e99a20609e5df794120db088e77a612d22c3f065fc23441105e7f4",
    2022: "fc3a359e4cdee6ddac72af55e1b6b16346b01c82734d39ac8c786cb22b50aec7",
    2024: "22b94a94371197f905ef0b814940e4819aaad6f33cb9e0b3a41d129a895da86a",
    2026: "c03eec5e0ff330f9dff24fb33f170ad87f520cc5d224a465cd037f50f6f487c4",
}
ASEC = "fe819d0d2fc4470c282e76c247b8aa8b6054811619730307e9f2fe6186707d93"
ASEC_URL = (
    "https://www2.census.gov/programs-surveys/cps/datasets/2026/march/asecpub26csv.zip"
)
GROUPS = ["professional", "service", "sales_office", "trades", "production_transport"]


def group(code):
    # PRDTOCC1 / PRSDOCC (detailed occupation recode).
    if 1 <= code <= 22:
        return next(i for i, end in enumerate([10, 15, 17, 20, 22]) if code <= end)
    return None


@dataclass(frozen=True)
class Loss:
    cell: int
    weight: float
    employed: bool
    dest: int | None
    ratio: float | None
    long: bool


def obtain(path, url, digest):
    if not path.exists():
        with urlopen(url, timeout=90) as response:
            raw = response.read()
        if sha256(raw).hexdigest() != digest:
            raise ValueError(f"Unexpected download for {path}")
        path.write_bytes(raw)
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Wrong vintage or corrupted file: {path}")


def dividends(cache):
    """Rank adults with positive previous-year wage income, splitting ties pro rata."""
    path = cache / "asec.zip"
    obtain(path, ASEC_URL, ASEC)
    groups = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    n = 0
    all_div = 0.0
    with ZipFile(path) as z, TextIOWrapper(z.open("pppub26.csv")) as stream:
        reader = csv.reader(stream)
        header = next(reader)
        fields = [header.index(x) for x in ("A_AGE", "MARSUPWT", "WSAL_VAL", "DIV_VAL")]
        for row in reader:
            age, weight, wage, div = (int(row[i]) for i in fields)
            if age < 20 or weight <= 0:
                continue
            weight /= 100
            all_div += div * weight
            if wage <= 0:
                continue
            n += 1
            band = sum(div >= floor for floor in [1, 500, 2500, 10000])
            cell = groups[wage][band]
            cell[0] += weight
            cell[1] += div * weight
    total, income = [
        sum(v[i] for g in groups.values() for v in g.values()) for i in (0, 1)
    ]
    brackets = dict(bottom=(0, 0.4), middle=(0.4, 0.9), top=(0.9, 1))
    counts = {k: [[0.0, 0.0] for _ in range(5)] for k in brackets}
    start = 0.0
    for _, group_data in sorted(groups.items()):
        size = sum(v[0] for v in group_data.values())
        for key, (a, b) in brackets.items():
            scale = (
                max(0.0, min(start + size, b * total) - max(start, a * total)) / size
            )
            for band, (mass, amount) in group_data.items():
                counts[key][band][0] += mass * scale
                counts[key][band][1] += amount * scale
        start += size
    shares = {}
    for key, (a, b) in brackets.items():
        shares[key] = [
            dict(prob=w / total / (b - a), relative_dividend=(d / w) / (income / total))
            for w, d in counts[key]
            if w > 0
        ]
    return dict(
        url=ASEC_URL,
        sha256=ASEC,
        wage_earners_n=n,
        weighted_count=total,
        share_of_adult_dividends=income / all_div,
        brackets=shares,
    )


def read(cache, year, base):
    url = f"https://www2.census.gov/programs-surveys/cps/datasets/{year}/supp/jan{year % 100}pub.zip"
    path = cache / f"{year}.zip"
    obtain(path, url, FILES[year])
    losses = []
    with ZipFile(path) as archive:
        (member,) = archive.namelist()
        for row in archive.open(member):
            if len(row.rstrip(b"\r\n")) != 1222:
                raise ValueError("Unexpected CPS record length")
            age, status = int(row[121:123]), int(row[179:181])
            if age < 20 or status not in range(1, 8):
                continue
            older = int(age >= 55)
            working = status <= 2
            dest = group(int(row[475:477])) if working else None
            if year == 2026 and dest is not None:
                wage, w = int(row[526:534]) / 100, int(row[602:612]) / 10000
                if wage > 0 and w > 0:
                    base[2 * dest + older].append((wage, w))
            reason, when, recall = (int(row[i : i + 2]) for i in (1002, 1004, 1006))
            if reason not in (1, 2, 3) or when not in (1, 2, 3) or recall == 1:
                continue
            weight = int(row[1190:1200]) / 10000
            if weight <= 0:
                continue
            origin = group(int(row[1024:1026]))
            # Public files sometimes encode high earnings as e.g. 1.13E6 cents.
            old, new = float(row[1127:1133]), float(row[1135:1141])
            losses.append(
                Loss(
                    -1 if origin is None else 2 * origin + older,
                    weight,
                    working,
                    dest,
                    new / old if working and min(old, new) > 0 else None,
                    int(row[1216:1220]) >= 300,
                )
            )
    return losses, url


def weighted(rows, f):
    return sum(r.weight * f(r) for r in rows) / sum(r.weight for r in rows)


def targets(rows):
    return {
        "employed": [r for r in rows if r.cell >= 0],
        "wage_drop_20": [
            r
            for r in rows
            if r.cell >= 0 and r.ratio is not None and r.dest is not None
        ],
    }


def event(name, r):
    return r.employed if name == "employed" else r.ratio <= 0.8


def audit(waves):
    # No later outcomes used to fit the conditional means. Test-year composition
    # is observed, so this is a transport check, not an unconditional forecast.
    fit = targets(waves[2018] + waves[2020])
    out = {}
    for year, losses in waves.items():
        long = [r for r in losses if r.long]
        record = dict(
            long_n=len(long),
            long_weight=round(sum(r.weight for r in long)),
            long_employed=weighted(long, lambda r: r.employed),
        )
        for name, rows in targets(losses).items():

            def value(r):
                return event(name, r)

            summary = dict(n=len(rows), observed=weighted(rows, value))
            if year > 2020:
                rates = [
                    weighted([r for r in fit[name] if r.cell == i], value)
                    for i in range(10)
                ]
                pooled = weighted(fit[name], value)
                summary.update(
                    predicted=weighted(rows, lambda r: rates[r.cell]),
                    pooled=pooled,
                    brier=weighted(rows, lambda r: (rates[r.cell] - value(r)) ** 2),
                    pooled_brier=weighted(rows, lambda r: (pooled - value(r)) ** 2),
                )
            record[name] = summary
        out[year] = record
    return out


def bands(sample):
    # Split survey mass exactly at within-cell earnings quintile boundaries.
    width = sum(w for wage, w in sample) / 5
    totals = [0.0] * 5
    start = 0.0
    for wage, w in sorted(sample):
        for k in range(5):
            overlap = max(0, min(start + w, (k + 1) * width) - max(start, k * width))
            totals[k] += overlap * wage
        start += w
    return [total / width for total in totals]


def build(cache):
    base = defaultdict(list)
    cache.mkdir(exist_ok=True, parents=True)
    waves, urls = {}, {}
    for year in FILES:
        waves[year], urls[year] = read(cache, year, base)
    fit = targets(waves[2018] + waves[2020])
    cells = []
    for i in range(10):
        losses = [r for r in fit["employed"] if r.cell == i]
        pairs = [r for r in fit["wage_drop_20"] if r.cell == i]
        transitions = defaultdict(list)
        for r in pairs:
            transitions[
                r.dest, 0 if r.ratio <= 0.8 else 1 if r.ratio < 1 else 2
            ].append(r)
        total = sum(r.weight for r in pairs)
        flows = [
            dict(
                destination=d,
                share=sum(r.weight for r in rows) / total,
                earnings_ratio=weighted(rows, lambda r: max(0.25, min(r.ratio, 2.0))),
            )
            for (d, band), rows in sorted(transitions.items())
        ]
        cells.append(
            dict(
                origin=i // 2,
                age="55+" if i % 2 else "20-54",
                wage_n=len(base[i]),
                population=sum(w for _, w in base[i]),
                wages=bands(base[i]),
                loss_n=len(losses),
                wage_pair_n=len(pairs),
                employment=weighted(losses, lambda r: r.employed),
                flows=flows,
            )
        )
    files = {
        "data/dividends.json": dividends(cache),
        "data/calibration.json": dict(groups=GROUPS, cells=cells),
        "reports/history.json": dict(urls=urls, sha256=FILES, waves=audit(waves)),
    }
    for name, obj in files.items():
        (ROOT / name).write_text(json.dumps(obj, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    build(Path(sys.argv[1]))
