"""Include local reports, policy decisions and the files needed for an offline replay."""

from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def inputs():
    files = {
        p
        for p in HERE.rglob("*")
        if p.is_file()
        and not any(x.startswith(".") for x in p.relative_to(HERE).parts)
        and p.suffix
        in {".py", ".json", ".txt", ".md", ".csv", ".sha256", ".xlsx", ".sh"}
    }
    for manifest in [
        HERE / "protocol.sha256",
        HERE / "answers.sha256",
        ROOT / "design_trial/inputs.sha256",
        ROOT / "function_trial/inputs.sha256",
        ROOT / "model_trial/inputs.sha256",
    ]:
        base = HERE if manifest.parent == HERE else ROOT
        files.add(manifest)
        files.update(
            (base / line.split(maxsplit=1)[1]).resolve()
            for line in manifest.read_text().splitlines()
        )
    return sorted(files)


if __name__ == "__main__":
    with zipfile.ZipFile(
        HERE / "LaborBench-language.zip", "w", compression=zipfile.ZIP_DEFLATED
    ) as package:
        for p in inputs():
            package.write(p, Path("labor_policy_bench") / p.relative_to(ROOT))
