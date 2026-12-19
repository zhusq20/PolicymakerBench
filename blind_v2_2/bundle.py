"""Reproducible offline archive. Include only required static and experiment files."""

from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED
from .trial import HERE, read, sha, verify
from .evaluate import OUT

BASE = HERE.parent
NAME = "c3-blind-01.zip"


def selected():
    verify()
    files = set(read("freeze.json")["sources"])
    files.update(read(BASE / "env_v2/protocol/lock.json")["sources"])
    files.update(
        r["file"]
        for r in read(BASE / "env_v2_2/protocol/lock.json")["archive"].values()
    )
    files.update(
        [
            "test_pilot.py",
            "reports/history.json",
            "ENV_V2_zh.md",
            "holdout_trial/scenarios.py",
            "direct_trial/evaluate.py",
            "direct_trial/questions.py",
        ]
    )
    for folder in ("function_trial", "design_trial", "model_trial"):
        spec = folder + "/inputs.sha256"
        files.add(spec)
        files.update(s.split()[1] for s in (BASE / spec).read_text().splitlines())
    for pattern in (
        "function_trial/*.py",
        "language_trial/results/policies/L??-Astra.py.txt",
        "language_trial/results/policies/L??-Sol.py.txt",
    ):
        files.update(str(f.relative_to(BASE)) for f in BASE.glob(pattern))
    files.update(
        str(f.relative_to(BASE))
        for f in HERE.rglob("*")
        if f.is_file()
        and "__pycache__" not in f.parts
        and not f.name.startswith(".")
        and not f.name.startswith(NAME)
        and f.suffix in (".py", ".json", ".jsonl", ".md", ".gz", ".html", ".csv")
    )
    return sorted(files)


def package(path: Path):
    with ZipFile(path, "x") as z:
        for name in selected():
            p = BASE / name
            if not p.resolve().is_relative_to(BASE):
                raise ValueError(name)
            entry = ZipInfo(name, date_time=(2026, 12, 17, 0, 0, 0))
            entry.compress_type = ZIP_STORED if name.endswith(".gz") else ZIP_DEFLATED
            z.writestr(entry, p.read_bytes())
    with ZipFile(path) as z:
        if z.testzip() is not None:
            raise ValueError("CRC")
        print(len(z.namelist()), "files", path.stat().st_size, "bytes")


if __name__ == "__main__":
    for f, h in read(OUT / "manifest.json").items():
        if sha(OUT / f if (OUT / f).exists() else HERE / f) != h:
            raise ValueError(f)
    package(HERE / NAME)
    (HERE / (NAME + ".sha256")).write_text(sha(HERE / NAME) + "  " + NAME + "\n")
