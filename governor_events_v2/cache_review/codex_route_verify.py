"""One same-model proxy request, isolated from paused governance runs."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from .. import cli_proxy_client as client

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(__file__).with_name("codex_route_verified")
TARGET = "gpt-6.3-astra"


def fingerprint(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def protected_files():
    paths = list((ROOT / "pilot_results").rglob("*"))
    paths += [ROOT / name for name in (
        "clients.py", "experiment.py", "protocol.py", "TASK_en.md",
        "cli_proxy_client.py", "cli_proxy_routes.json",
    )]
    return {str(p.relative_to(ROOT)): fingerprint(p)
            for p in paths if p.is_file()}


def write(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def main():
    OUT.mkdir(exist_ok=False)
    before = protected_files()
    paused = json.loads((ROOT / "pilot_results/paused.json").read_text())
    assert paused["collectors_stopped"] and not paused["formal_started"]
    assert not (ROOT / "formal_results").exists()
    route, config, _, base = client.connection("codex")
    config_path = Path(route["config"])
    config_hash = fingerprint(config_path)
    available = [m["id"] for m in client.models("codex")]
    assert TARGET in available
    assert not config.get("oauth-model-alias")
    body = dict(
        model=TARGET, instructions="You are a helpful assistant.",
        input=[{"role": "user", "content": [
            {"type": "input_text", "text": "Reply with exactly OK."}]}],
        reasoning={"effort": "medium"}, max_output_tokens=64,
        store=False, stream=False,
    )
    write("before.json", dict(
        checked=datetime.now(timezone.utc).isoformat(), endpoint=base + route["endpoint"],
        target=TARGET, target_advertised=True, model_count=len(available),
        catalog_sources=config.get("models"), config_sha256=config_hash,
        protected_files=before, config_already_updated=True,
        config_modified_by_this_check=False, proxy_restarted_by_this_check=False,
    ))
    write("request.json", dict(body=body, excluded_from_governance=True))
    try:
        raw = client.request_native("codex", body,
                                    session_id="policymaker-codex-route-verified")
        visible = client.visible_response("codex", raw)
        result = dict(**visible, success=(visible["model"] == TARGET
                                         and visible["output"].strip() == "OK"))
    except Exception as exc:
        result = dict(success=False, error_type=type(exc).__name__,
                      status=getattr(exc, "status", None),
                      detail=getattr(exc, "detail", str(exc))[:2500])
    result.update(completed=datetime.now(timezone.utc).isoformat(),
                  requested_model=TARGET, inference_requests=1,
                  excluded_from_governance=True,
                  protected_files_unchanged=before == protected_files(),
                  config_unchanged=config_hash == fingerprint(config_path),
                  formal_results_absent=not (ROOT / "formal_results").exists())
    write("result.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    assert result["success"] and result["protected_files_unchanged"]
    assert result["config_unchanged"] and result["formal_results_absent"]


if __name__ == "__main__":
    main()
