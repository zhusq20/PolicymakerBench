"""Validated public-history layout, independent of diagnostic runners."""

import json
from .protocol import DATA_MARKER

def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)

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
    task,raw=source_messages[1]["content"].split(DATA_MARKER,1)
    data=json.loads(raw)
    observation=data["observation"]
    assert set(data)=={"field_table","initial_local_brief","observation"}
    assert set(observation)=={"quarter","profile","law","history"}
    messages=[dict(role="system",content=source_messages[0]["content"]+LAYOUT_RULE)]
    stable=[task+FIELD+compact(data["field_table"]),INITIAL+compact(data["initial_local_brief"])]
    stable.extend(HISTORY+compact(row) for row in observation["history"])
    for text in stable:
        messages.extend([dict(role="user",content=text),dict(role="assistant",content="收到")])
    current={k:v for k,v in observation.items() if k!="history"}
    messages.append(dict(role="user",content=CURRENT+compact(current)))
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


