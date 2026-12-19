"""Build a deterministic ZIP without weights, binaries or any inference cache."""

from zipfile import ZipFile, ZipInfo, ZIP_STORED, ZIP_DEFLATED
from .registry import HERE, ORIGINAL, read, sha, require, labels
from .score import OUT, manifest

NAME = "c3-six-models.zip"


def bundle():
    labels()
    require(manifest(OUT) == read(OUT / "manifest.json"), "results modified")
    first = ORIGINAL / "c3-blind-01.zip"
    require(
        sha(first) == (ORIGINAL / "c3-blind-01.zip.sha256").read_text().split()[0],
        "original archive mismatch",
    )
    with ZipFile(first) as old, ZipFile(HERE / NAME, "x") as out:
        require(old.testzip() is None, "original archive CRC")
        for member in old.infolist():
            out.writestr(member, old.read(member))
        for key, h in read("lock.json")["old"].items():
            name = f"blind_v2_2/{key}"
            if name not in out.namelist():
                require(sha(ORIGINAL / key) == h, name)
                out.writestr(
                    ZipInfo(name, (2026, 12, 17, 0, 0, 0)),
                    (ORIGINAL / key).read_bytes(),
                )
        for p in sorted(HERE.rglob("*")):
            if (
                not p.is_file()
                or "__pycache__" in p.parts
                or p.name.startswith(".")
                or p.suffix
                not in (".py", ".md", ".json", ".jsonl", ".html", ".gz", ".csv")
            ):
                continue
            require(p.resolve().is_relative_to(HERE), "unexpected link")
            info = ZipInfo(str(p.relative_to(HERE.parent)), (2026, 12, 17, 0, 0, 0))
            info.compress_type = ZIP_STORED if p.suffix == ".gz" else ZIP_DEFLATED
            out.writestr(info, p.read_bytes())
    with ZipFile(HERE / NAME) as archive:
        require(archive.testzip() is None, "archive CRC")
        print(len(archive.namelist()), "files")
    (HERE / (NAME + ".sha256")).write_text(sha(HERE / NAME) + "  " + NAME + "\n")


if __name__ == "__main__":
    bundle()
