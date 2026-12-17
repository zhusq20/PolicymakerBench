"""Assemble the offline reproduction package with exactly the required prior inputs."""

from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def included_files():
    files = {
        p
        for p in HERE.glob("*")
        if p.suffix in (".py", ".json", ".sh", ".sha256", ".md")
    }
    files.update((HERE / "answers").glob("*.json"))
    files.update(p for p in (HERE / "results").rglob("*") if p.is_file())
    for manifest in [
        HERE / "protocol.sha256",
        ROOT / "design_trial/inputs.sha256",
        ROOT / "function_trial/inputs.sha256",
        ROOT / "model_trial/inputs.sha256",
    ]:
        base = HERE if manifest.parent == HERE else ROOT
        files.update(
            (base / line.split(maxsplit=1)[1]).resolve()
            for line in manifest.read_text().splitlines()
        )
    return sorted(files)


if __name__ == "__main__":
    with zipfile.ZipFile(
        HERE / "LaborBench-holdout.zip", "w", compression=zipfile.ZIP_DEFLATED
    ) as package:
        for p in included_files():
            package.write(p, Path("labor_policy_bench") / p.relative_to(ROOT))
