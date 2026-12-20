"""Offline-only cache-friendly layout proposal; no model calls or runner changes.

Build each request only from that quarter's public input. Never retain an older
current-law snapshot or read any model answer. This is a new, unbenchmarked
message layout, not a replacement for the frozen governance protocol.
"""

from copy import deepcopy
import hashlib
import json

from . import append_probe as p

OUT = p.HERE / "prompt_layout_candidate"
VERSION = "public-history-prefix-v1-draft"
FIELD = "\n\nFIELD_TABLE_JSON\n"
INITIAL = "INITIAL_LOCAL_BRIEF_JSON\n"
HISTORY = "PUBLIC_HISTORY_RECORD_JSON\n"
CURRENT = "CURRENT_PUBLIC_STATE_JSON\n"
LAYOUT_RULE = (
    "\n\nInput layout: FIELD_TABLE_JSON defines the fields; INITIAL_LOCAL_BRIEF_JSON "
    "is the initial public brief; PUBLIC_HISTORY_RECORD_JSON messages are completed "
    "quarters in chronological order; the final CURRENT_PUBLIC_STATE_JSON gives "
    "the current quarter, profile, and law. Together these are the supplied public "
    "input for this decision. Every intervening assistant acknowledgment '收到' is "
    "a fixed formatting placeholder, not a previous policy decision or recommendation. "
    "Decide only for the quarter in CURRENT_PUBLIC_STATE_JSON."
)


def build(source_messages):
    assert [m["role"] for m in source_messages]==["system","user"]
    task,raw=source_messages[1]["content"].split(p.MARKER,1)
    data=json.loads(raw)
    observation=data["observation"]
    assert set(data)=={"field_table","initial_local_brief","observation"}
    assert set(observation)=={"quarter","profile","law","history"}
    messages=[dict(role="system",content=source_messages[0]["content"]+LAYOUT_RULE)]
    stable=[task+FIELD+p.compact(data["field_table"]),INITIAL+p.compact(data["initial_local_brief"])]
    stable.extend(HISTORY+p.compact(row) for row in observation["history"])
    for text in stable:
        messages.extend([dict(role="user",content=text),dict(role="assistant",content="收到")])
    current={k:v for k,v in observation.items() if k!="history"}
    messages.append(dict(role="user",content=CURRENT+p.compact(current)))
    assert reconstruct(messages)==data
    return messages


def reconstruct(messages):
    assert messages[0]["role"]=="system"
    users=[]
    for index,message in enumerate(messages[1:-1],1):
        assert message["role"]==("user" if index%2 else "assistant")
        if message["role"]=="assistant":
            assert message["content"]=="收到"
        else:
            users.append(message["content"])
    assert messages[-1]["role"]=="user" and messages[-1]["content"].startswith(CURRENT)
    fields=json.loads(users[0].split(FIELD,1)[1])
    assert users[1].startswith(INITIAL)
    initial=json.loads(users[1][len(INITIAL):])
    history=[]
    for text in users[2:]:
        assert text.startswith(HISTORY)
        history.append(json.loads(text[len(HISTORY):]))
    current=json.loads(messages[-1]["content"][len(CURRENT):])
    assert set(current)=={"quarter","profile","law"}
    assert [row["q"] for row in history]==list(range(1,current["quarter"]))
    return dict(field_table=fields,initial_local_brief=initial,observation=dict(**current,history=history))


def claude_fragment(messages,ttl="5m"):
    assert ttl in ("5m","1h")
    result=dict(system=[dict(type="text",text=messages[0]["content"])],messages=[
        dict(role=m["role"],content=[dict(type="text",text=m["content"])]) for m in messages[1:]])
    # Mark the most recent two stable public blocks, never the changing current state.
    stable=[i for i,m in enumerate(result["messages"][:-1]) if m["role"]=="user"]
    for index in stable[-2:]:
        result["messages"][index]["content"][0]["cache_control"]={"type":"ephemeral","ttl":ttl}
    return result


def antigravity_fragment(messages):
    return dict(systemInstruction=dict(parts=[dict(text=messages[0]["content"])]),contents=[
        dict(role="model" if m["role"]=="assistant" else m["role"],parts=[dict(text=m["content"])])
        for m in messages[1:]])


def verify_and_export():
    p.check()
    protected={str(path):p.fingerprint(path) for path in
        (p.PILOT/"lock.json",p.PILOT/"paused.json",p.HERE.parent/"protocol.py",p.HERE.parent/"clients.py")}
    rows,inputs=[],{}
    for seed in (6550100,6550101):
        files=sorted((p.PILOT/"gemini"/str(seed)).glob("q*/request.json"),key=lambda x:int(x.parent.name[1:]))
        previous=None
        for source in files:
            inputs[str(source.relative_to(p.ROOT))]=p.fingerprint(source)
            original=p.read(source)["messages"]
            messages=build(original)
            quarter=p.public_data(original)["observation"]["quarter"]
            assert original[1]["content"].split(p.MARKER,1)[0]==messages[1]["content"].split(FIELD,1)[0]
            if previous:
                # The old current-state tail is intentionally not retained.
                assert messages[:len(previous)-1]==previous[:-1]
            a,b=claude_fragment(messages),antigravity_fragment(messages)
            assert a["system"][0]["text"]==b["systemInstruction"]["parts"][0]["text"]
            assert [(x["role"],x["content"][0]["text"]) for x in a["messages"]]==[
                ("assistant" if x["role"]=="model" else x["role"],x["parts"][0]["text"]) for x in b["contents"]]
            markers=[i for i,x in enumerate(a["messages"]) if "cache_control" in x["content"][0]]
            assert len(markers)==2 and max(markers)<len(a["messages"])-1
            assert sum(m["content"].startswith(CURRENT) for m in messages)==1
            stable_chars=sum(len(m["content"]) for m in messages[:-1])
            rows.append(dict(source_seed=seed,quarter=quarter,logical_messages=len(messages),
                public_data_reconstructed_exactly=True,previous_stable_prefix_preserved=previous is not None,
                only_current_law_snapshot=True,stable_prefix_characters=stable_chars,
                current_state_tail_characters=len(messages[-1]["content"]),claude_cache_blocks=markers))
            if seed==6550100 and quarter in (29,30):
                p.write(OUT/f"q{quarter}_logical_messages.json",messages)
                p.write(OUT/f"q{quarter}_claude_message_fragment.json",a)
                p.write(OUT/f"q{quarter}_antigravity_message_fragment.json",b)
            previous=messages
    assert {path:p.fingerprint(p.Path(path)) for path in protected}==protected
    result=dict(passed=True,checked=p.now(),version=VERSION,verified_inputs=len(rows),
        actual_model_calls=0,only_saved_request_files_read=True,no_prior_answers_read=True,
        source_sha256=p.fingerprint(p.Path(__file__)),input_sha256=inputs,protected_sha256=protected,
        original_protocol_and_pause_unchanged=True,
        scope="Exact public-data reconstruction and stable-prefix construction only. No cache hit, model interpretation, Claude CLI transmission or output-quality claim. Native message fragments omit model/generation settings and are not complete runnable requests.",
        rows=rows)
    p.write(OUT/"verification.json",result)
    print(json.dumps({k:v for k,v in result.items() if k not in ("rows","input_sha256","protected_sha256")},indent=2))


if __name__=="__main__":
    verify_and_export()
