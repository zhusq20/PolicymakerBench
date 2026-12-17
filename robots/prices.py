"""Optional rebuilding of the China industrial producer price indices."""

import argparse
import csv
import hashlib
from pathlib import Path
from urllib.request import urlopen

from bs4 import BeautifulSoup

SOURCES = {
    "2006/html/I0913C.HTM": "710e51c6f8e2756e277ecbc09ce6ac0bd00bce5ffd438dfe894308b42cc1bdc6",
    "2007/html/I0916C.HTM": "c6f359a892989903bdc73a60a0169e20cc2e7420293ed2aceb4a29c3b6d25c8f",
    "2010/html/I0912C.HTM": "0eba86937083380aa0b488ed8cd89f3703e3075ea8badadb6ed6940b85c86603",
    "2012/html/I0912C.HTM": "625346e5f6699e4d743459747477762bb96e2e846b408e0a175a98a47034f3a5",
}
CODES = [0, *range(13, 38), *range(39, 44)]


def build(cache, out):
    values, names = {}, {}
    cache.mkdir(parents=True, exist_ok=True)
    for path, digest in SOURCES.items():
        file = cache / path.replace("/html/", "_")
        if not file.exists():
            file.write_bytes(
                urlopen("https://www.stats.gov.cn/sj/ndsj/" + path, timeout=40).read()
            )
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError("Check for revisions: " + path)
        soup = BeautifulSoup(data.decode("gb18030"), "html.parser")
        rows = [
            [td.get_text(strip=True) for td in tr.select("td")]
            for tr in soup.select("tr")
        ]
        rows = [r for r in rows if len(r) >= 5 and r[-1] and r[-1][0].isdigit()]
        years = list(map(int, rows[0][1:]))
        if path.startswith("2006"):
            assert rows[1][0] == "全部工业品"
            for year, idx in zip(years, rows[1][1:], strict=True):
                if year in (2001, 2002):
                    for k in CODES:
                        values[k, year] = float(idx)
            continue
        assert (
            len(rows) == 40
            and rows[7][0].startswith("农副")
            and rows[-4][0].startswith("废弃")
        )
        for k, row in zip(CODES, [rows[1], *rows[7:-3]], strict=True):
            if k != 0:
                assert names.setdefault(k, row[0][:4]) == row[0][:4]
            for y, p in zip(years, row[1:], strict=True):
                if y <= 2010:
                    assert values.setdefault((k, y), float(p)) == float(p)
    with out.open("w", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["industry", *range(2001, 2011)])
        for k in CODES:
            writer.writerow([k, *[values[k, y] for y in range(2001, 2011)]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.cache, args.output)
