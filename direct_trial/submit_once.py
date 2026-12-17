"""One stateless call per model and economy. No simulator scoring in this process."""

import json
import sys
import subprocess
from concurrent.futures import ThreadPoolExecutor
from time import time
from questions import HERE, MODELS, save
from collect import request, PORTS


def submit(job):
    task, model = job
    prompt = json.loads((HERE / "prompts" / (task + ".json")).read_text())
    path = HERE / "answers" / (task + "-" + model + ".json")
    if path.exists():
        return
    start = time()
    try:
        row = request(model, prompt, 2026121700 + int(task[1:]))
    except Exception as e:
        print(task, model, "NO RESPONSE", type(e).__name__, str(e)[:90], flush=True)
        return
    row.update(
        task=task, model=MODELS[model], start=start, elapsed=round(time() - start, 2)
    )
    save(path, row)
    print(task, model, row["elapsed"], len(row["output"]), flush=True)


if __name__ == "__main__":
    subprocess.run(
        ["sha256sum", "--quiet", "-c", "protocol.sha256"], cwd=HERE, check=True
    )
    names = [m for m in MODELS if (m in PORTS) == (sys.argv[1] == "local")]
    jobs = [
        (p.stem, m) for p in sorted((HERE / "prompts").glob("*.json")) for m in names
    ]
    with ThreadPoolExecutor(int(sys.argv[2])) as pool:
        list(pool.map(submit, jobs))
