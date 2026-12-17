"""Optional network audit of disclosed numbers. Never overwrite the as-released panel."""

import argparse
import csv
import hashlib
import re
from pathlib import Path

from bs4 import BeautifulSoup
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

ROOT = Path(__file__).resolve().parent


def rows(name):
    with (ROOT / "data" / (name + ".csv")).open() as f:
        yield from csv.DictReader(f)


def number_in(value, text):
    whole, point, part = value.partition(".")
    token = whole if len(whole) < 4 else whole[:-3] + "[, ]?" + whole[-3:]
    if point:
        token += r"\." + part
    return bool(re.search(r"(?<!\d)" + token + r"(?!\d)", text))


def inspect(row, cache):
    key = row["id"]
    path = cache / key
    try:
        if not path.is_file():
            with requests.Session() as s:
                s.mount(
                    "https://",
                    HTTPAdapter(
                        max_retries=Retry(
                            total=2,
                            backoff_factor=2,
                            status_forcelist=(429, 502, 503, 504),
                        )
                    ),
                )
                response = s.get(row["url"], timeout=50)
                response.raise_for_status()
                data = response.content
        else:
            data = path.read_bytes()
        if row["format"] == "PDF":
            # PyMuPDF is not thread-safe. Use pdf text extraction in a process per worker.
            import pymupdf

            with pymupdf.open(stream=data, filetype="pdf") as doc:
                content = " ".join(p.get_text() for p in doc)
        else:
            content = BeautifulSoup(data, "html.parser").get_text(" ", strip=True)
        content = " ".join(content.split())
        missing = [v for v in row["values"] if not number_in(v, content)]
        if not missing and not path.exists():
            path.write_bytes(data)
        state = "missing " + ",".join(missing) if missing else "matched"
        h = hashlib.sha256(data).hexdigest()
        return (
            key,
            state,
            "same"
            if row.get("sha256") == h
            else ("changed" if "sha256" in row else "unversioned"),
        )
    except Exception as exc:
        return key, "error " + str(exc)[:120], "unavailable"


def run(cache):
    from concurrent.futures import ProcessPoolExecutor
    from itertools import repeat

    cache.mkdir(exist_ok=True, parents=True)
    index = {r["id"]: r for r in rows("sources")}
    for r in rows("reported"):
        index[r["id"]]["values"] = [
            r[k] for k in ["intake_meur", "backlog_meur", "sales_meur", "staff_end"]
        ]
    for r in rows("annual"):
        key = "A" + r["year"]
        index[key] = dict(
            id=key, url=r["source"], format="PDF", values=[r["hires"], r["resigned"]]
        )
    with ProcessPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(inspect, index.values(), repeat(cache)))
    print(
        "Checked",
        len(results),
        "reports. Numeric checks test presence, not field definitions.",
    )
    for key, stat, sha in results:
        if stat != "matched" or sha == "changed":
            print(key, stat, sha)
    if any(stat != "matched" for _, stat, _ in results):
        raise SystemExit(1)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cache", type=Path)
    run(p.parse_args().cache)
