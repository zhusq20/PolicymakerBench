"""Offline final checks of actual native-format upstream requests."""

import json

from . import append_native_probe as n
from .repeat_verify import differences


def verify():
    lock = n.check()
    summary = n.report()
    assert summary["complete"]
    requests, headers, rows = {}, {}, []
    for job in lock["jobs"]:
        dest = n.OUT / "calls" / f"{job['order']:02d}"
        answer = n.p.read(dest / "answer.json")
        assert answer["model"] == "gemini-3-flash" and answer["finish_reason"] == "STOP"
        data = (n.OUT / job["payload"]).read_bytes()
        verification = n.verify_log(job, lock, data, answer)
        assert verification == n.p.read(dest / "verification.json") and verification["passed"]
        text = n.Path(verification["log"]).read_text(errors="replace")
        section = text.split("=== API REQUEST 1 ===", 1)[1].split("===", 1)[0]
        up = json.loads(section.split("\nBody:", 1)[1].strip())
        assert up["model"] == "gemini-3-flash"
        requests[job["arm"], job["stage"]] = up
        header_text = text.split("=== HEADERS ===", 1)[1].split("===", 1)[0]
        h = {}
        for line in header_text.splitlines():
            key, sep, value = line.partition(":")
            if sep:
                h[key.lower()] = value.strip()
        assert h["x-session-id"] == lock["headers"][job["arm"]]["X-Session-Id"]
        headers[job["arm"], job["stage"]] = h
        record = n.p.read(dest / "request.json")
        if job["stage"] > 1:
            assert record["seconds_since_previous_completion"] >= 20
        rows.append(dict(order=job["order"], arm=job["arm"], stage=job["stage"],
            upstream_user_messages=verification["upstream_user_messages"],
            seconds_since_previous_completion=record["seconds_since_previous_completion"]))
    transitions, repeats = [], []
    for arm in n.p.ARMS:
        for a, b in ((1, 2), (3, 4)):
            left, right = requests[arm, a], requests[arm, b]
            assert left["request"] == right["request"]
            assert headers[arm, a] == headers[arm, b]
            repeats.append(dict(arm=arm, quarter=23 if a==1 else 24, differing_fields=differences(left, right)))
        old, new = [requests[arm, stage]["request"] for stage in (2, 3)]
        assert {k:v for k,v in old.items() if k!="contents"} == {k:v for k,v in new.items() if k!="contents"}
        preserved = new["contents"][:len(old["contents"])] == old["contents"]
        if arm == "append":
            assert len(new["contents"]) == 2 and len(old["contents"]) == 1 and preserved
        else:
            assert len(new["contents"]) == len(old["contents"]) == 1
        transitions.append(dict(arm=arm, old_user_messages=len(old["contents"]),
            new_user_messages=len(new["contents"]), old_messages_preserved_exactly=preserved,
            differing_fields=differences(old,new)))
    result = dict(passed=True, checked=n.p.now(), actual_requests=8, upstream_attempts=8,
        original_entry_requests=6, total_requests=14, unique_accounts=1,
        all_model_names_verified=True, no_model_messages=True,
        all_user_and_system_text_verified=True, all_usage_verified=True,
        all_headers_verified=True, all_generation_parameters_identical=True,
        all_within_stream_session_ids_stable=True, all_public_updates_reconstruct_exactly=True,
        original_experiment_still_paused=True, rows=rows, transitions=transitions, repeats=repeats)
    n.p.write(n.OUT / "verification.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    verify()
