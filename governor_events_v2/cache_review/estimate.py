"""Offline estimates from saved usage; never sends a model request."""

import json
from pathlib import Path

from .transport import user_chunks, visible_messages

HERE = Path(__file__).parent
PILOT = HERE.parent / "pilot_results"


def load(path):
    return json.loads(path.read_text())


def estimate():
    pause = load(PILOT / "pause_review.json")
    findings = {}
    for model in ("gpt", "claude", "gemini"):
        paths = [p for p in sorted((PILOT / model / "6550100").glob("q*/request.json"))
                 if (p.parent / "answer.json").exists()]
        chunks = [user_chunks(load(p)["messages"][1]["content"]) for p in paths]
        reusable = 0
        for prev, current in zip(chunks, chunks[1:]):
            assert current[:len(prev) - 1] == prev[:-1]
            reusable += len("".join(prev[:-1]).encode())
        measured = pause["models"][model]["first_path_tokens"]
        findings[model] = dict(saved_quarters=len(paths),
            input_tokens=measured["input"], actual_cached_read_tokens=measured["cached"],
            actual_cached_read_fraction=measured["cached"] / measured["input"],
            reusable_task_text_bytes_fraction=reusable / sum(len("".join(c).encode()) for c in chunks),
            note="Task text byte overlap is not the tokenizer overlap or the actual provider cache hit rate.")
    usage = pause["models"]["claude"]["first_path_tokens"]
    uncache = usage["input"] - usage["cache_write"] - usage["cached"]
    # Public Sonnet 5.5 standard API prices, USD per million tokens, checked 2026-12-19.
    rates = dict(input=2., output=10., write_1h=4., write_5m=2.5, read=0.1)
    old = (uncache * rates["input"] + usage["cache_write"] * rates["write_1h"]
           + usage["cached"] * rates["read"] + usage["output"] * rates["output"]) / 1e6
    shorter = (uncache * rates["input"] + usage["cache_write"] * rates["write_5m"]
               + usage["cached"] * rates["read"] + usage["output"] * rates["output"]) / 1e6
    reported = pause["models"]["claude"]["list_cost_usd"]
    assert abs(old - reported) < 1e-9
    same_text = visible_messages(load(HERE / "claude_ttl_1h.json")) == visible_messages(load(HERE / "claude_ttl_5m.json"))
    assert same_text
    safe = dict(visible_messages_identical_in_stub=True,
                per_path_list_price_usd_before=old, per_path_list_price_usd_after=shorter,
                saving_fraction=1-shorter/old, tokens_saved=0,
                formal_48_paths_usd_before=48*old, formal_48_paths_usd_after=48*shorter,
                formal_48_paths_usd_saved=48*(old-shorter),
                assumptions="Same usage and outputs; 5-minute cache-write tariff. API list-price equivalent, not a subscription invoice. Live caching not tested.")
    raw = pause["projection"]["formal_48_each"]
    inputs = 48 * sum(m["forty_quarter_estimate"]["input"] for m in pause["models"].values())
    outputs = 48 * sum(m["forty_quarter_estimate"]["output"] for m in pause["models"].values())
    potential = []
    for hit in (0.90, 0.95):
        remaining = usage["input"] * (1-hit)
        reads = usage["input"] * hit
        cost = (remaining*rates["write_5m"] + reads*rates["read"] + usage["output"]*rates["output"])/1e6
        potential.append(dict(assumed_input_read_hit_fraction=hit, total_usage_tokens=raw,
                              uncached_input_plus_output_tokens=inputs*(1-hit)+outputs,
                              claude_per_path_api_list_usd=cost, claude_saving_fraction=1-cost/old,
                              status="Hypothetical only: current wrappers and endpoints do not establish this hit rate. Do not use as committed budget."))
    summary = dict(inference_calls=0, experiment_still_paused=True, measured=findings,
                   rates_usd_per_million=rates, safe_claude_ttl_change=safe,
                   formal_48_total_usage_tokens_still=raw, hypothetical_high_reuse=potential,
                   sources=["https://platform.claude.com/docs/en/build-with-claude/prompt-caching",
                            "https://developers.openai.com/api/docs/guides/prompt-caching",
                            "https://aistudio.google.com/docs/caching"],
                   verified_scope="Offline payload equality, saved usage arithmetic, and local CLIProxyAPI source inspection. No live inference or paid cache probe.")
    (HERE / "estimate.json").write_text(json.dumps(summary, indent=2) + "\n")
    return summary


if __name__ == "__main__":
    result = estimate()
    print(json.dumps(result, indent=2))
