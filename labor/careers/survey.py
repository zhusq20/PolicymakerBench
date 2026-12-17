"""CPS displaced-worker and outgoing-rotation records. No individual data exported."""
import csv
import hashlib
import sys
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from prepare import FILES, obtain  # noqa: E402

HASHES = {
    2010: "6069fac346cb0b7e4eb6651bed0040cd0ef115d269d581278d8091f5e2b24ab7",
    2012: "0d491c73cf018d1afb62c0a80ad64dd30262e05d07eced26f54d04ebe81c4024",
    2014: "430417e4a593c8ff839eb64d2c677b87378702bf9326a4c8866a53acc4c2c030",
    2016: "ca9239be358248b039fb84a5441e7b7aba7bf2168041b50063505ad7c97ce09d",
    **FILES,
}
OUT = HERE / "results"
CUTOFF = 2018
OCC = range(1, 23)
NAMES = ("management business computing engineering science community legal education "
         "media healthcare healthcare_support protective food cleaning personal_care "
         "sales office farming construction repair production transport").split()


def prices():
    file = HERE / "CPIAUCNS.csv"
    if hashlib.sha256(file.read_bytes()).hexdigest() != "f6db628852b6dc4cb4a7b5c881ccaba61f2ea12edbf7fb16df564b3017be4876":
        raise ValueError("Changed CPI vintage")
    with file.open() as f:
        data = {r["observation_date"][:7]: float(r["CPIAUCNS"])
                for r in csv.DictReader(f) if r["CPIAUCNS"]}
    for y in range(2007, 2026):
        values = [v for k, v in data.items() if str(k).startswith(f"{y}-")]
        assert len(values) == (11 if y == 2025 else 12)
        data[y] = mean(values)
    return data


@dataclass(frozen=True)
class Worker:
    survey: int
    lost: int
    weight: float
    employed: bool
    origin: int
    dest: int
    weeks: int
    jobs: int
    old: float
    new: float
    old_ft: bool
    new_ft: bool
    topcoded: bool
    hourly_ratio: float | None
    tenure: int
    old_class: int
    new_class: int
    nominal: float | None
    old_hours: int | None
    new_hours: int | None
    main_hours: int | None
    old_rate: float | None
    new_rate: float | None
    old_extras: int
    new_extras: int
    rate_topcoded: bool

    @property
    def match(self):
        return self.employed and self.origin in OCC and self.dest in OCC

    @property
    def paired(self):
        return self.match and min(self.old, self.new) > 0

    @property
    def gap(self):
        return 1 if self.weeks < 13 else 2 if self.weeks < 26 else 3

    @property
    def moved(self):
        return self.origin != self.dest

    @property
    def ratio(self):
        return self.new/self.old

    @property
    def current_hours(self):
        # Prefer hours at the quoted pay rate. For jobs without this answer
        # use usual hours on the main job only, never last week's actual hours.
        return self.new_hours or self.main_hours


def read_wave(y, cpi, base):
    cache = ROOT / "data/raw/cps"
    cache.mkdir(parents=True, exist_ok=True)
    file = cache / f"{y}.zip"
    obtain(file, f"https://www2.census.gov/programs-surveys/cps/datasets/{y}/supp/jan{y%100}pub.zip", HASHES[y])
    start = 950 if y <= 2016 else 1000
    with ZipFile(file) as z:
        member, = z.namelist()
        for r in z.open(member):
            r = r.rstrip(b"\r\n")
            if len(r) != start+222:
                raise ValueError(f"Unexpected record length in {y}")
            if y == CUTOFF and int(r[179:181]) in (1,2) and int(r[121:123]) >= 20:
                occ = int(r[475:477])
                pay, wt = int(r[526:534])/100, int(r[602:612])/10000
                if occ in OCC and min(pay,wt)>0:
                    base[occ].append((pay,wt))
            s = r[start:]
            if int(s[220:222]) != 1 or int(r[121:123]) < 20:
                continue
            when, weight = int(s[4:6]), int(s[190:200])/10000
            if when not in (1,2,3) or weight <= 0:
                continue
            lost = y-4+when
            adj = cpi[lost]/cpi[f"{y}-01"]
            old, new = float(s[127:133])/100, float(s[135:141])/100
            old_h, new_h = float(s[40:44]), float(s[93:97])
            hourly = new_h/old_h*adj if min(old_h,new_h)>0 and int(s[36:38])==int(s[89:91])==1 else None
            # Only the hourly branch asks for hours at the stated rate.
            old_paid = int(s[36:38]) == 1 and old_h > 0
            new_paid = int(s[89:91]) == 1 and new_h > 0
            h0, h1, main = int(s[46:48]), int(s[101:103]), int(r[217:219])
            yield Worker(y, lost, weight, int(r[179:181]) in (1,2), int(s[24:26]), int(r[475:477]),
                         int(s[82:85]), int(s[85:87]), old*cpi["2018-01"]/cpi[lost],
                         new*cpi["2018-01"]/cpi[f"{y}-01"], int(s[34:36])==1,
                         int(r[396:398])==1, 1 in (int(s[133:135]),int(s[141:143])),
                         hourly,int(s[216:220]),int(s[12:14]),int(r[431:433]),
                         new/old if min(old,new)>0 else None,
                         h0 if old_paid and h0>0 else None, h1 if new_paid and h1>0 else None,
                         main if main>0 else None,
                         old_h/100*cpi["2018-01"]/cpi[lost] if old_paid else None,
                         new_h/100*cpi["2018-01"]/cpi[f"{y}-01"] if new_paid else None,
                         int(s[38:40]), int(s[91:93]), 1 in (int(s[44:46]),int(s[97:99])))


def official(rows):
    # BLS Table 7 includes workers without a reported wage in the totals.
    full = [r for r in rows if r.employed and r.old_ft and r.tenure>=300 and 1<=r.old_class<=5]
    paid = [r for r in full if r.new_ft and 1<=r.new_class<=5]
    bins = [0.]*4
    for r in paid:
        x = r.nominal
        if x is not None:
            bins[int(x>0.8)+int(x>=1)+int(x>=1.2)] += r.weight
    return [round(v/1000) for v in [sum(r.weight for r in full),sum(r.weight for r in paid),*bins]]


def write(name,header,rows):
    OUT.mkdir(exist_ok=True)
    with (OUT / (name+".csv")).open("w") as f:
        w = csv.writer(f,lineterminator="\n")
        w.writerow(header.split())
        w.writerows(rows)


def load():
    cpi = prices()
    base = {i:[] for i in OCC}
    waves = {y:list(read_wave(y,cpi,base)) for y in HASHES}
    return base,waves
