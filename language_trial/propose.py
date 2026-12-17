import sys
import subprocess
from concurrent.futures import ThreadPoolExecutor
from protocol import HERE, WORLDS, save, prompt
from client import ask


def propose(job):
    t, m = job
    path = HERE / "policies" / f"{t}-{m}.json"
    if path.exists():
        return
    try:
        r = ask(m, prompt(t), seed=2026121700 + int(t[1:]))
    except Exception as e:
        print(t, m, "no response", type(e).__name__, str(e)[:80], flush=True)
        return
    save(path, dict(task=t, **r))
    print(t, m, r["elapsed"], len(r["output"]), flush=True)


if __name__ == "__main__":
    subprocess.run(
        ["sha256sum", "--quiet", "-c", "protocol.sha256"], cwd=HERE, check=True
    )
    jobs = [(t, m) for t in WORLDS for m in sys.argv[2:]]
    with ThreadPoolExecutor(int(sys.argv[1])) as pool:
        list(pool.map(propose, jobs))
