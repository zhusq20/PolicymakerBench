"""Eight-call native-format amendment after the six-call boundary failure."""

import argparse
from copy import deepcopy
from datetime import datetime
import fcntl
import hashlib
import json
from pathlib import Path
import re
import secrets
import time
import urllib.request

from . import append_probe as p
from .isolated_probe import LOGS
from .repeat_verify import differences

OUT = p.OUT / "native"


def freeze():
    original = p.check()
    assert not p.read(p.OUT / "transport_check.json")["passed"]
    assert len(list((p.OUT / "calls").glob("*/request.json"))) == 6
    if OUT.exists():
        raise ValueError("Native amendment already exists")
    pair = original["pairs"][1]
    headers, payloads = {}, {}
    for arm in p.ARMS:
        namespace = secrets.token_hex(16)
        for quarter in (23, 24):
            source = p.read(p.OUT / "payloads" / "pair2" / arm / f"q{quarter}.json")
            messages = deepcopy(source["messages"])
            for message in messages:
                message["content"] = message["content"].replace(pair["namespaces"][arm], namespace)
            if quarter == 23:
                headers[arm] = p.proxy_headers(messages, original["config"]["model"])
            body = dict(systemInstruction=dict(parts=[dict(text=messages[0]["content"])]),
                        contents=[dict(role="user", parts=[dict(text=m["content"])]) for m in messages[1:]],
                        generationConfig=dict(maxOutputTokens=4096, thinkingConfig=dict(includeThoughts=True, thinkingLevel="MEDIUM")))
            name = f"payloads/{arm}/q{quarter}.json"
            path = OUT / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(json.dumps(body).encode())
            payloads[name] = p.fingerprint(path)
    jobs = []
    for stage, (quarter, name) in enumerate(p.STAGES, 1):
        # Balance who is sent first at the two initial/repeat pairs.
        order = ("append", "joined") if stage in (1, 3) else ("joined", "append")
        for arm in order:
            jobs.append(dict(order=len(jobs)+1, arm=arm, stage=stage, quarter=quarter,
                             name=name, payload=f"payloads/{arm}/q{quarter}.json"))
    lock = dict(created=p.now(), source_seed=6550101, max_requests=8, prior_requests=6,
                total_cap=16, automatic_retries=0, minimum_same_stream_gap_seconds=20,
                endpoint=original["config"]["base_url"].removesuffix("/v1") + "/v1beta/models/" + original["config"]["model"] + ":generateContent",
                headers=headers, jobs=jobs, payload_sha256=payloads,
                source_sha256=p.fingerprint(Path(__file__)),
                amendment="Fresh independent namespaces; same public-data update protocol, native Gemini input format for both arms. Eight calls on one saved path, six earlier Chat Completions calls excluded from the boundary comparison. Verify actual contents after every call; stop on any mismatch or error. No model answer is ever fed back.")
    p.write(OUT / "lock.json", lock)
    return check()


def check():
    p.check()
    lock = p.read(OUT / "lock.json")
    assert p.fingerprint(Path(__file__)) == lock["source_sha256"]
    assert len(list((p.OUT / "calls").glob("*/request.json"))) == 6
    for name, digest in lock["payload_sha256"].items():
        assert p.fingerprint(OUT / name) == digest
    for arm in p.ARMS:
        old, new = [p.read(OUT / f"payloads/{arm}/q{q}.json") for q in (23, 24)]
        assert old["systemInstruction"] == new["systemInstruction"]
        assert old["generationConfig"] == new["generationConfig"]
        assert all(c["role"] == "user" for c in new["contents"])
        if arm == "append":
            assert new["contents"][:-1] == old["contents"]
        else:
            assert new["contents"][0]["parts"][0]["text"].startswith(old["contents"][0]["parts"][0]["text"])
    for quarter in (23, 24):
        normalized = []
        for arm in p.ARMS:
            body = p.read(OUT / f"payloads/{arm}/q{quarter}.json")
            normalized.append((body["systemInstruction"]["parts"][0]["text"].split("\n", 1)[1],
                "".join(part["text"] for c in body["contents"] for part in c["parts"]).split("\n", 1)[1]))
        assert normalized[0] == normalized[1]
    return lock


def verify_log(job, lock, data, answer):
    for _ in range(20):
        files = list(LOGS.glob("v1beta-models-*.log"))
        for file in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[:30]:
            text = file.read_text(errors="replace")
            if answer["response_id"] not in text:
                continue
            section = text.split("=== REQUEST BODY ===", 1)[1].split("===", 1)[0].strip()
            if section.encode() != data:
                continue
            section = text.split("=== API REQUEST 1 ===", 1)[1].split("===", 1)[0]
            up = json.loads(section.split("\nBody:", 1)[1].strip())
            request = up["request"]
            body = json.loads(data)
            usage_section = text.split("=== API RESPONSE 1 ===", 1)[1].split("===", 1)[0]
            usage = json.loads(usage_section[usage_section.index("{"):])["response"]["usageMetadata"]
            assert usage == answer["usage"]
            assert len(re.findall(r"=== API REQUEST \d+ ===", text)) == 1
            assert "".join(x["text"] for x in request["systemInstruction"]["parts"]) == body["systemInstruction"]["parts"][0]["text"]
            assert all(c["role"] == "user" for c in request["contents"])
            assert "".join(x["text"] for c in request["contents"] for x in c["parts"]) == "".join(x["text"] for c in body["contents"] for x in c["parts"])
            auth = re.search(r"auth_id=([^,\n]+)", section)
            assert auth
            # Only a one-way account fingerprint is retained, never credentials.
            result = dict(passed=request["contents"] == body["contents"], log=str(file),
                upstream_user_messages=len(request["contents"]), client_user_messages=len(body["contents"]),
                no_model_messages=True, all_visible_text_verified=True, upstream_usage_verified=True,
                upstream_attempts=1, account_fingerprint=hashlib.sha256(auth.group(1).encode()).hexdigest(),
                session_id=request.get("sessionId"), generation_config=request["generationConfig"],
                request_sha256=hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest())
            return result
        time.sleep(.25)
    raise ValueError("Could not find native upstream log")


def run():
    lock = check()
    key, last = p.proxy_key(), {}
    with (OUT / "running.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for job in lock["jobs"]:
            check()
            dest = OUT / "calls" / f"{job['order']:02d}"
            if (dest / "answer.json").exists():
                assert p.read(dest / "verification.json")["passed"]
                last[job["arm"]] = datetime.fromisoformat(p.read(dest / "answer.json")["completed"]).timestamp()
                continue
            if (dest / "request.json").exists():
                raise ValueError("Pending or failed request; no automatic retry")
            previous = last.get(job["arm"])
            if previous:
                time.sleep(max(0, previous + 20 - time.time()))
            data = (OUT / job["payload"]).read_bytes()
            p.write(dest / "request.json", dict(job=job, started=p.now(), payload_sha256=hashlib.sha256(data).hexdigest(),
                seconds_since_previous_completion=time.time()-previous if previous else None))
            request = urllib.request.Request(lock["endpoint"], data=data, headers={"Authorization":"Bearer "+key,
                "Content-Type":"application/json", **lock["headers"][job["arm"]]})
            try:
                with urllib.request.urlopen(request, timeout=180) as response:
                    raw = json.load(response)
                candidates = raw["candidates"]
                assert len(candidates) == 1
                parts = candidates[0]["content"]["parts"]
                assert not any("functionCall" in part for part in parts)
                content = "".join(part.get("text", "") for part in parts if not part.get("thought"))
                assert content.strip() and raw.get("responseId") and raw.get("usageMetadata")
                answer = dict(content=content, response_id=raw["responseId"], model=raw.get("modelVersion"),
                    finish_reason=candidates[0].get("finishReason"), usage=raw["usageMetadata"], completed=p.now())
                p.write(dest / "answer.json", answer)
                last[job["arm"]] = datetime.fromisoformat(answer["completed"]).timestamp()
                verification = verify_log(job, lock, data, answer)
                p.write(dest / "verification.json", verification)
                assert verification["passed"], "Native endpoint also merged user messages"
                report()
            except BaseException as exc:
                p.write(dest / "failure.json", dict(ended=p.now(), error_type=type(exc).__name__))
                raise RuntimeError("Native comparison stopped: " + type(exc).__name__) from None


def report():
    lock = check()
    rows, verifications = [], {}
    for job in lock["jobs"]:
        dest = OUT / "calls" / f"{job['order']:02d}"
        if not (dest / "verification.json").exists():
            continue
        answer, verification = p.read(dest / "answer.json"), p.read(dest / "verification.json")
        verifications[job["order"]] = verification
        usage = answer["usage"]
        cached, inputs = usage.get("cachedContentTokenCount", 0), usage["promptTokenCount"]
        outputs = usage["candidatesTokenCount"] + usage.get("thoughtsTokenCount", 0)
        assert inputs+outputs == usage["totalTokenCount"]
        rows.append(dict(**job, input=inputs, output=outputs, cached=cached, total=inputs+outputs,
                         fraction=cached/inputs, boundaries_preserved=verification["passed"]))
    assert len({v["account_fingerprint"] for v in verifications.values()}) <= 1
    assert len({json.dumps(v["generation_config"], sort_keys=True) for v in verifications.values()}) <= 1
    for arm in p.ARMS:
        stream = [r for r in rows if r["arm"] == arm]
        assert len({verifications[r["order"]]["session_id"] for r in stream}) <= 1
        for a, b in zip(stream, stream[1:]):
            if a["stage"] in (1, 3):
                assert verifications[a["order"]]["request_sha256"] == verifications[b["order"]]["request_sha256"]
    result = dict(checked=p.now(), complete=len(rows)==8 and all(r["boundaries_preserved"] for r in rows),
        calls=len(rows), rows=rows, totals={k:sum(r[k] for r in rows) for k in ("input", "output", "cached", "total")},
        original_experiment_still_paused=True)
    p.write(OUT / "summary.json", result)
    if rows:
        print(json.dumps(rows[-1]), flush=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "run", "report"))
    args = parser.parse_args()
    {"freeze":freeze, "run":run, "report":report}[args.action]()
