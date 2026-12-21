"""Run the formal 10,000-adult / 500-firm task, optionally saving every account."""

import argparse
import importlib
import json
from pathlib import Path

from .accounting import serializable
from .config import DEVELOPMENT_SEEDS
from .law import Law
from .protocol import conduct
from .release import design, verify_sources
from .scenarios import scenario


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--demo", action="store_true", help="Keep policy; no API calls")
    mode.add_argument("--policy", type=Path, help="JSON file with the full five-channel law; no API calls")
    mode.add_argument("--responder", help="Trusted Python module:function accepting message lists and returning raw model text")
    parser.add_argument("--seed", type=int, default=DEVELOPMENT_SEEDS[0])
    parser.add_argument("--future", choices=("limited", "moderate", "rapid"), default="moderate")
    parser.add_argument("--out", type=Path, required=True, help="New output directory; never overwrite")
    parser.add_argument("--trace", action="store_true", help="Save each resident, firm and provider ledger as NPZ")
    parser.add_argument("--design", type=Path, help="Verify a previously frozen source manifest before execution")
    args = parser.parse_args()
    release = json.loads(args.design.read_text()) if args.design else design()
    verify_sources(release["source_sha256"])
    if args.demo:
        respond = lambda _: '{"law":null,"note":"Keep the standing law."}'
    elif args.policy:
        source = args.policy.read_text()
        Law(source)
        reply = json.dumps(dict(law=json.loads(source), note="Execute the supplied fixed policy."))
        respond = lambda _: reply
    else:
        module, name = args.responder.split(":", 1)
        respond = getattr(importlib.import_module(module), name)
    args.out.mkdir(parents=True, exist_ok=False)
    (args.out / "design.json").write_text(json.dumps(release, ensure_ascii=False, indent=2))
    result = conduct(scenario(args.seed, args.future), respond,
                     trace_dir=args.out / "ledgers" if args.trace else None)
    result["task"] = dict(seed=args.seed, future=args.future, mode="demo" if args.demo else "policy" if args.policy else "responder",
                          responder=args.responder)
    verify_sources(release["source_sha256"])
    (args.out / "result.json").write_text(json.dumps(serializable(result), ensure_ascii=False, indent=2))
    print(json.dumps(dict(population=result["population"], status=result["status"],
                         score=result["score"], elapsed_simulation_seconds=result["elapsed_seconds"],
                         output=str(args.out.resolve())), ensure_ascii=False))


if __name__ == "__main__":
    main()
