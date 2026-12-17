"""Text inference adapter based on EngineeringDataFactory/experiments/oneshot/collect.py."""

import json
import subprocess


def check(condition, reason):
    if not condition:
        raise RuntimeError(reason)


DISABLED = """multi_agent multi_agent_v2 shell_tool unified_exec apps plugins
browser_use computer_use image_generation hooks memories shell_snapshot
daemon_auto_start skill_mcp_dependency_install""".split()


class Client:
    """Local stdio client. Use only the current authenticated CLI's model provider."""

    def __init__(self, tmp):
        self.tmp = tmp
        cmd = ["codex", "app-server", "--stdio"]
        for cfg in (
            "web_search=disabled",
            "project_doc_max_bytes=0",
            "approval_policy=never",
            "mcp_servers={}",
        ):
            cmd += ["-c", cfg]
        for flag in DISABLED:
            cmd += ["--disable", flag]
        self.proc = subprocess.Popen(
            cmd,
            cwd=tmp,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self.seq = 0

    def close(self):
        self.proc.terminate()
        try:
            self.proc.wait(timeout=6)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()

    def send(self, method, params, request=True):
        message = dict(method=method, params=params)
        if request:
            self.seq += 1
            message["id"] = self.seq
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def receive(self):
        line = self.proc.stdout.readline()
        check(line, "client closed")
        msg = json.loads(line)
        check(
            "method" not in msg or "id" not in msg,
            "unexpected tool or permission request",
        )
        return msg

    def rpc(self, method, params):
        self.send(method, params)
        while True:
            msg = self.receive()
            if msg.get("id") == self.seq:
                check("result" in msg, f"{method} rejected")
                return msg["result"]

    def start(self, model, effort, prompt):
        self.rpc(
            "initialize",
            dict(
                clientInfo=dict(name="laborbench", version="0.1.0"),
                capabilities=dict(experimentalApi=True),
            ),
        )
        self.send("initialized", {}, request=False)
        started = self.rpc(
            "thread/start",
            dict(
                ephemeral=True,
                model=model,
                allowProviderModelFallback=False,
                approvalPolicy="never",
                sandbox="read-only",
                cwd=self.tmp,
                environments=[],
                dynamicTools=[],
                baseInstructions=prompt[0]["content"],
                config=dict(model_reasoning_effort=effort, web_search="disabled"),
            ),
        )
        check(
            started["model"] == model and started["reasoningEffort"] == effort,
            "wrong model or effort",
        )
        check(
            started["modelProvider"] == "openai"
            and not started.get("instructionSources"),
            "unexpected provider or project instructions",
        )
        check(
            started["sandbox"] == dict(type="readOnly", networkAccess=False),
            "unexpected sandbox",
        )
        return started["thread"]["id"]

    def answer(self, tid, prompt, effort):
        self.send(
            "turn/start",
            dict(
                threadId=tid,
                effort=effort,
                input=[dict(type="text", text=prompt[1]["content"], text_elements=[])],
            ),
        )
        items, finals, usage = [], [], None
        started = 0
        while True:
            msg = self.receive()
            method, p = msg.get("method"), msg.get("params", {})
            if "id" in msg:
                check(
                    msg["id"] == self.seq and "result" in msg, "turn request rejected"
                )
                continue
            if p.get("threadId") not in (None, tid):
                continue
            if method == "model/rerouted":
                raise RuntimeError("model changed")
            if method == "turn/started":
                started += 1
            if method in ("item/started", "item/completed"):
                item = p["item"]
                check(
                    item["type"] in ("userMessage", "agentMessage", "reasoning"),
                    "unexpected non-text activity",
                )
                if method == "item/completed":
                    items.append(item["type"])
                    if (
                        item["type"] == "agentMessage"
                        and item.get("phase") == "final_answer"
                    ):
                        finals.append(item["text"])
            if method == "thread/tokenUsage/updated":
                usage = p["tokenUsage"]["total"]
            if method == "turn/completed":
                check(
                    p["turn"]["status"] == "completed" and started == 1,
                    "turn incomplete",
                )
                check(
                    items.count("userMessage") == 1 and len(finals) <= 1,
                    "ambiguous response",
                )
                return dict(
                    output=finals[0] if finals else "",
                    usage=usage,
                    items=items,
                    turns=started,
                    final_messages=len(finals),
                )
