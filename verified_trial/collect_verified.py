"""One anonymous submission per call. No access to rankings, scores or prior translations."""

import sys
from concurrent.futures import ThreadPoolExecutor
from time import sleep
from roles import HERE, KEYS, record, clean, run, prompt, code, digest, read

T = "gpt-6.2-sol"
V = "gpt-6.3-astra"
EFFORT = ["low", "low", "medium"]


def syntax(draft):
    if draft.startswith("FAIL ") and draft[5:].strip():
        return "FAIL", ""
    try:
        code(draft)
    except (ValueError, TypeError, ArithmeticError, SyntaxError, RecursionError) as e:
        return "SYNTAX", f"解析检查未通过 {str(e)[:160]}"
    return "OK", ""


def path(k, s, i):
    return HERE / "calls" / f"{k}-{s}{i}.json"


def load_or_request(f, m, p, effort, offline):
    if not offline:
        for attempt in range(3):
            try:
                return run(f, m, p, effort)
            except Exception as e:
                if f.exists() or attempt == 2:
                    raise
                print("reconnect", f.name, type(e).__name__, flush=True)
                sleep(3 * (attempt + 1))
    r = read(f)
    assert digest(p) == r["sha256"] and m == r["model"] and r["effort"] == effort
    assert r["turns"] == r["final_messages"] == 1 and set(r["items"]) <= {
        "reasoning",
        "agentMessage",
        "userMessage",
    }
    return r["output"].strip()


def chain(k, offline=False):
    data = record(k)
    prev = err = None
    rows = []
    for i, effort in enumerate(EFFORT):
        tr = prompt(data, prev, err)
        raw = load_or_request(path(k, "t", i), T, tr, effort, offline)
        draft = clean(raw)
        fmt, problem = syntax(draft)
        v = load_or_request(path(k, "v", i), V, prompt(data, draft), effort, offline)
        ok = v == "PASS" and fmt != "SYNTAX"
        rows.append(
            dict(
                key=k,
                step=i,
                effort=effort,
                kind=fmt,
                draft=draft,
                cleaned=raw != draft,
                verdict=v,
                passed=int(ok),
            )
        )
        if not offline:
            print(k, i, fmt, v[:10], flush=True)
        if ok:
            break
        prev = draft
        err = (
            " ".join(x for x in (problem, v if v.startswith("REJECT ") else "") if x)
            or "核验输出无法解析，请独立复核。"
        )
    return rows


def process(k):
    try:
        return chain(k)
    except Exception as e:
        print("INCOMPLETE", k, str(e)[:120], flush=True)
        return []


if __name__ == "__main__":
    import subprocess
    from pilot import check

    check()
    subprocess.run(
        ["sha256sum", "--quiet", "-c", "protocol.sha256"], check=True, cwd=HERE
    )
    with ThreadPoolExecutor(int(sys.argv[1])) as pool:
        batches = list(pool.map(process, KEYS))
    assert len(batches) == 72 and all(batches)
    print(
        "Complete",
        sum(len(x) for x in batches),
        "translation/verification pairs.",
        flush=True,
    )
