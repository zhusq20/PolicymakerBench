"""Create a portable, offline replay. No credentials or model files."""

from pathlib import Path
import sys
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from language_trial.bundle import inputs  # noqa: E402


def main():
    paths = set(inputs())
    paths.update(
        p
        for p in HERE.rglob("*")
        if p.is_file()
        and not any(part.startswith(".") for part in p.relative_to(HERE).parts)
        and p.suffix
        in {".md", ".py", ".sh", ".txt", ".csv", ".xlsx", ".sha256", ".json"}
    )
    with zipfile.ZipFile(
        HERE / "LaborBench-verified.zip", "w", compression=zipfile.ZIP_DEFLATED
    ) as z:
        for p in sorted(paths):
            z.write(p, Path("labor_policy_bench") / p.relative_to(ROOT))
        print("archived", len(paths), "files")


if __name__ == "__main__":
    main()
