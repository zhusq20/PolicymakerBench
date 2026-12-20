"""Opt-in cache payload helpers; no inference and no changes to the pilot client.

Text is sliced, never parsed and reserialized. Fresh decisions still carry only
the two original messages. Cache hints are transport metadata, not instructions.
"""

from copy import deepcopy
import hashlib
import json

MARKER = "\n\nPUBLIC_INPUT_JSON\n"
HISTORY = '"observation":{"history":['


def user_chunks(text):
    data_start = text.index(MARKER) + len(MARKER)
    start = text.index(HISTORY, data_start) + len(HISTORY)
    data = json.loads(text[data_start:])
    history = data["observation"]["history"]
    chunks = [text[:start]]
    cursor = start
    decoder = json.JSONDecoder()
    for i, expected in enumerate(history):
        before = cursor
        if i:
            if text[cursor] != ",":
                raise ValueError("Unexpected history serialization")
            cursor += 1
        actual, cursor = decoder.raw_decode(text, cursor)
        if actual != expected:
            raise ValueError("History mismatch")
        chunks.append(text[before:cursor])
    if text[cursor] != "]":
        raise ValueError("Unexpected end of history")
    chunks.append(text[cursor:])
    if "".join(chunks) != text:
        raise AssertionError("Text must remain byte-for-byte identical")
    return chunks


def claude_blocks(messages, ttl="1h"):
    if [m["role"] for m in messages] != ["system", "user"]:
        raise ValueError("Expected one system message and one user message")
    blocks = [dict(type="text", text=part) for part in user_chunks(messages[1]["content"])]
    # The previous quarter's boundary is at most two blocks behind this one.
    # Add only ONE marker; the CLI currently adds two system markers and a tail marker.
    blocks[-2]["cache_control"] = dict(type="ephemeral", ttl=ttl)
    return blocks


def proxy_headers(messages, model):
    """Stable routing only. No conversation identifier or prior answers in the body.

    Use the exact initial prefix before any quarterly history, scoped to a model.
    The proxy treats this header as session affinity. Its upstream implementation
    and actual cache hit rate must be checked before production activation.
    """
    prefix = user_chunks(messages[1]["content"])[0]
    key = hashlib.sha256((model + "\0" + messages[0]["content"] + "\0" + prefix).encode()).hexdigest()
    return {"X-Session-Id": "policymaker-cache-" + key[:32]}


def visible_messages(native):
    """Compare all visible text, including CLI-added reminders, not only task text."""
    def joined(value):
        if isinstance(value, str):
            return value
        if any(b.get("type") != "text" for b in value):
            raise ValueError("Only text payloads can be compared")
        return "".join(b["text"] for b in value)
    return [("system", joined(native.get("system", [])))] + [
        (m["role"], joined(m["content"])) for m in native["messages"]]


def annotate_native_claude(native, ttl="5m"):
    """A direct Messages API / request-middleware candidate, preserving ALL text.

    It is not wired into the authenticated CLI or the running proxy. The CLI may
    discard cache hints supplied on stdin; native annotation avoids that loss.
    A changing environment reminder before the task will still prevent hits.
    """
    result = deepcopy(native)
    result.pop("cache_control", None)
    for b in result.get("system", []):
        b.pop("cache_control", None)
    matches = 0
    for m in result["messages"]:
        new = []
        for b in m["content"]:
            b.pop("cache_control", None)
            if m["role"] == "user" and b.get("type") == "text" and MARKER in b["text"]:
                parts = [dict(type="text", text=p) for p in user_chunks(b["text"])]
                parts[-2]["cache_control"] = dict(type="ephemeral", ttl=ttl)
                new += parts
                matches += 1
            else:
                new.append(b)
        m["content"] = new
    if matches != 1 or visible_messages(result) != visible_messages(native):
        raise ValueError("Payload annotation must preserve every visible message")
    return result
