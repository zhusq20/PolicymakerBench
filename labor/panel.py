"""Build a contiguous monthly US panel from the archived source files."""
import csv
import hashlib
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "raw"
SERIES = dict(E="CE16OV", U="UNEMPLOY", N="LNS15000000", V="JTSJOL",
              hires="JTSHIL", vr="JTSJOR", ur="UNRATE", lfpr="CIVPART",
              long="LNS13025703")
for k, flow in enumerate(("EE", "UE", "NE", None, "EU", "UU", "NU", None, "EN", "UN", "NN")):
    if flow:
        SERIES[flow] = f"LNS{170+k}00000"


def read_fred(code):
    with (RAW / (code + ".csv")).open() as f:
        rows = csv.reader(f)
        assert next(rows) == ["observation_date", code]
        return {d[:7]: float(v) for d, v in rows if v}


def read_e2e():
    with ZipFile(RAW / "e2e.xlsx") as z:
        strings = [s.findtext("{*}t") for s in ElementTree.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = ElementTree.fromstring(z.read("xl/worksheets/sheet3.xml"))
    rows = iter(sheet.findall(".//{*}row"))
    names = [strings[int(c.findtext("{*}v"))] for c in next(rows)]
    assert names[:5] == ["year", "month", "date_formatted", "FMP_NSA", "FMP_SA"]
    out = {}
    for row in rows:
        cells = {c.get("r")[0]: c.findtext("{*}v") for c in row}
        if cells.get("E"):
            d = f"{cells['A']}-{int(cells['B']):02}"
            if d not in ("2025-10", "2025-11"):  # FMP forecasts
                out[d] = float(cells["E"])
    return out


def build(path, *, evaluation=False):
    for line in (RAW / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((RAW / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Source file changed: {name}")
    data = {name: read_fred(code) for name, code in SERIES.items()}
    data["switch"] = read_e2e()
    with path.open("w") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["month", *data])
        dates = range(2025*12, 2026*12+9) if evaluation else range(2000*12+11, 2025*12+9)
        for i in dates:
            d = f"{i//12}-{1+i%12:02}"
            if evaluation and d in ("2025-10", "2025-11"):
                w.writerow([d, *(col.get(d, "") for col in data.values())])
            else:
                w.writerow([d, *(col[d] for col in data.values())])


if __name__ == "__main__":
    build(ROOT / "panel.csv")
    build(ROOT / "evaluation.csv", evaluation=True)
