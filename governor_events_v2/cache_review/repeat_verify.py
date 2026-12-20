"""Offline verification of exact-repeat cache controls from existing proxy logs."""

import hashlib
import json
import os
import re

from . import repeat_probe as p


def differences(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        return [x for key in sorted(a.keys() | b.keys())
                for x in differences(a.get(key), b.get(key), path + "." + key)]
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [x for i, (left, right) in enumerate(zip(a, b))
                for x in differences(left, right, path + f"[{i}]")]
    return [] if a == b else [path]


def verify():
    lock = p.check()
    summary = p.read(p.OUT / "summary.json")
    assert summary["complete"]
    by_response_id = {}
    for job in lock["jobs"]:
        answer = p.read(p.destination(job) / "answer.json")
        by_response_id[answer["response_id"]] = job
    assert len(by_response_id) == 8
    matched, auth_ids, upstream_requests, rows, incoming_header_sets = set(), set(), {}, [], {}
    for file in p.LOGS.glob("v1-chat-completions-*.log"):
        text = file.read_text(errors="replace")
        if not any(ns in text for ns in lock["namespaces"].values()):
            continue
        section = text.split("=== RESPONSE ===", 1)[1]
        raw = json.loads(section[section.index("{"):])
        if raw.get("id") not in by_response_id:
            continue
        assert raw["id"] not in matched
        matched.add(raw["id"])
        job = by_response_id[raw["id"]]
        order = job["order"]
        dest = p.destination(job)
        answer = p.read(dest / "answer.json")
        request = p.read(dest / "request.json")
        incoming_body = text.split("=== REQUEST BODY ===", 1)[1].split("===", 1)[0].strip().encode()
        assert incoming_body == (p.OUT / job["payload"]).read_bytes()
        assert hashlib.sha256(incoming_body).hexdigest() == request["payload_sha256"]
        header_text = text.split("=== HEADERS ===", 1)[1].split("===", 1)[0]
        headers = {}
        for line in header_text.splitlines():
            key, sep, value = line.partition(":")
            if sep:
                headers[key.lower()] = value.strip()
        assert headers.get("x-session-id") == lock["headers"][job["arm"]].get("X-Session-Id")
        incoming_header_sets[order] = headers
        section = text.split("=== API REQUEST 1 ===", 1)[1].split("===", 1)[0]
        upstream = json.loads(section.split("\nBody:", 1)[1].strip())
        upstream_requests[order] = upstream
        auth = re.search(r"auth_id=([^,\n]+)", section)
        assert auth
        auth_ids.add(auth.group(1))
        section = text.split("=== API RESPONSE 1 ===", 1)[1].split("===", 1)[0]
        response = json.loads(section[section.index("{"):])["response"]
        usage = response["usageMetadata"]
        measured = p.measure(answer)
        assert measured["input"] == usage["promptTokenCount"]
        assert measured["cached"] == usage.get("cachedContentTokenCount", 0)
        assert measured["output"] == usage["candidatesTokenCount"] + usage.get("thoughtsTokenCount", 0)
        assert answer["usage"]["total_tokens"] == measured["total"]
        parsed_answer = p.proxy_reply(raw, lock["config"]["model"])
        assert all(answer[key] == value for key, value in parsed_answer.items())
        attempts = len(re.findall(r"=== API REQUEST \d+ ===", text))
        assert attempts == 1
        if job["stage"] > 1:
            assert request["seconds_since_previous_completion"] >= 20
        rows.append(dict(**job, log=str(file), input_body_byte_identical=True,
                         incoming_header_matches=True, upstream_usage_matches=True,
                         saved_final_answer_matches=True, upstream_attempts=attempts,
                         upstream_session_id=upstream.get("request", {}).get("sessionId"),
                         **measured))
    assert len(matched) == 8 and len(auth_ids) == 1
    repeat_pairs, quarter_changes = [], []
    for arm in p.ARMS:
        jobs = [j for j in lock["jobs"] if j["arm"] == arm]
        for a, b in [(jobs[0], jobs[1]), (jobs[2], jobs[3])]:
            assert incoming_header_sets[a["order"]] == incoming_header_sets[b["order"]]
            left, right = upstream_requests[a["order"]], upstream_requests[b["order"]]
            repeat_pairs.append(dict(arm=arm, quarter=a["quarter"], orders=[a["order"], b["order"]],
                                     all_client_headers_identical=True,
                                     upstream_differing_fields=differences(left, right),
                                     upstream_contents_identical=left["request"].get("contents") == right["request"].get("contents"),
                                     upstream_system_instruction_identical=left["request"].get("systemInstruction") == right["request"].get("systemInstruction"),
                                     upstream_session_id_identical=left["request"].get("sessionId") == right["request"].get("sessionId")))
        old, new = [upstream_requests[j["order"]]["request"] for j in (jobs[1], jobs[2])]
        def texts(req):
            return "\n".join(part.get("text", "") for message in req.get("contents", []) for part in message.get("parts", []))
        old_text, new_text = texts(old), texts(new)
        shared = len(os.path.commonprefix([old_text, new_text]))
        quarter_changes.append(dict(arm=arm, old_input_characters=len(old_text), new_input_characters=len(new_text),
                                    shared_prefix_characters=shared,
                                    shared_fraction_of_old_input_characters=shared / len(old_text),
                                    system_instruction_identical=old.get("systemInstruction") == new.get("systemInstruction"),
                                    old_message_parts=[len(m.get("parts", [])) for m in old.get("contents", [])],
                                    new_message_parts=[len(m.get("parts", [])) for m in new.get("contents", [])],
                                    upstream_differing_fields=differences(old, new)))
    assert all(r["upstream_contents_identical"] and r["upstream_system_instruction_identical"] and r["upstream_session_id_identical"] for r in repeat_pairs)
    result = dict(checked=p.now(), actual_requests=8, actual_upstream_attempts=8,
                  unique_auth_accounts=1, all_payload_bytes_and_headers_verified=True,
                  all_usage_verified_against_upstream=True, all_saved_final_answers_verified=True,
                  all_minimum_intervals_verified=True, original_pause_unchanged=True,
                  repeat_pairs=repeat_pairs, quarter_changes=quarter_changes, rows=sorted(rows, key=lambda x: x["order"]))
    p.write(p.OUT / "verification.json", result)
    print(json.dumps({key: value for key, value in result.items() if key != "rows"}, indent=2))
    return result


if __name__ == "__main__":
    verify()
