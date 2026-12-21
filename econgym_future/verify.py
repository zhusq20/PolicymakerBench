"""Run a small, offline EconGym integration experiment and invariant checks."""
import argparse
import contextlib
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np

UPSTREAM_COMMIT = "f0ccbb89869c96ea7058e9539a38c6a637402603"
HERE = Path(__file__).resolve().parent
POLICIES = {"flat_income_tax_15pct": 0.15,
            "flat_income_tax_27pct": 0.27,
            "flat_income_tax_40pct": 0.40}


def config(households, steps):
    from utils.config import load_config
    cfg = load_config("technology").Environment
    cfg.env_core.episode_length = steps
    for entity in cfg.Entities:
        p = entity.entity_args.params
        if entity.entity_name == "households":
            p.type = "ramsey"  # fixed population; no retirement/birth mechanism
            p.households_n = households
        if entity.entity_name == "government":
            p.tax_type = "ai_agent"
    return cfg


def actions(env, tax):
    # Deliberately fixed household behavior isolates the production extension.
    # This is NOT an estimate of household responses to AI or fiscal policy.
    return {
        "households": np.tile([0.30, 0.50], (env.households.households_n, 1)),
        "government": {"tax": np.array([tax, 0.0, 0.0, 0.0, 0.189])},
        "market": np.empty((1, 0)), "bank": np.empty(0),
    }


def numeric_state(env, obs):
    """Capture every numeric entity attribute plus observations/rewards."""
    def convert(value):
        if isinstance(value, np.ndarray):
            return value.tolist()
        if isinstance(value, np.generic):
            return value.item()
        if isinstance(value, (bool, int, float)):
            return value
        if isinstance(value, dict):
            return {k: convert(v) for k, v in value.items() if convert(v) is not None}
        return None
    out = {"observations": convert(obs), "rewards": convert(getattr(env, "rewards", {}))}
    for name, entity in {"households": env.households, "market": env.market,
                         "bank": env.bank, "government": env.main_gov,
                         "environment": env}.items():
        out[name] = {k: convert(v) for k, v in vars(entity).items()
                     if not k.startswith("_") and not k.startswith("current_technology")
                     and k != "current_productivity_multiplier" and convert(v) is not None}
    return out


def fingerprint(state):
    return hashlib.sha256(json.dumps(state, sort_keys=True, allow_nan=False).encode()).hexdigest()


def run(factory, seed, tax, households, steps):
    np.random.seed(seed)
    env = factory(config(households, steps))
    rows, states = [], []
    for step in range(steps):
        prior_rate = env.bank.base_interest_rate
        obs, reward, done = env.step(actions(env, tax), t=step)
        h, m, g, b = env.households, env.market, env.main_gov, env.bank
        output = float(m.Yt_j.sum())
        consumed = float(h.final_consumption.sum())
        spending = float(np.asarray(g.gov_spending).sum())
        wage_income = float((h.e * np.dot(h.ht * h.h_ij_ratio, m.WageRate)).sum())
        fiscal_error = float(g.Bt_next - ((1 + prior_rate) * g.Bt
                             + np.sum(g.gov_spending * m.price) - g.tax_array.sum()))
        household_error = float(np.max(np.abs(h.at_next - (
            h.at - h.asset_tax + h.income - h.income_tax
            - np.sum(h.final_consumption * m.price.T, axis=1).reshape(-1, 1)))))
        # The bank can restrict investment after the real-goods calculation.
        # Report the resulting unallocated goods; do not hide it by clipping.
        residual = m.Yt_j - h.final_consumption.sum(axis=0)[:, None] - g.gov_spending
        residual -= (m.Kt_next - (1 - b.depreciation_rate) * m.Kt) / m.price
        row = {
            "step": step + 1, "output_per_household": output / households,
            "consumption_per_household": consumed / households,
            "mean_household_utility": float(np.mean(reward["households"])),
            "government_reward": float(reward["government"]["tax"][0]),
            "wage_per_effective_hour": float(m.WageRate.item()),
            "labor_income_share_of_output": wage_income / output,
            "capital_elasticity": float(m.alpha),
            "household_income_gini": float(env.income_gini),
            "government_debt_to_output": float(g.Bt_next / g.GDP),
            "next_capital": float(m.Kt_next.sum()),
            "household_consumption_plus_gov_spending_to_output": (consumed + spending) / output,
            "unallocated_goods_to_output": float(residual.sum() / output),
            "government_budget_error": fiscal_error,
            "max_household_budget_error": household_error,
            "done": bool(done),
        }
        assert np.isfinite(list(v for v in row.values())).all(), row
        assert abs(fiscal_error) < 1e-6 and household_error < 1e-6, row
        states.append(fingerprint(numeric_state(env, obs)))
        rows.append(row)
        if done:
            break
    return rows, states


def mechanism_checks(cfg):
    from adapter import FutureEconomicSociety, FutureTechnology
    np.random.seed(7)
    env = FutureEconomicSociety(cfg, FutureTechnology(
        enabled=True, starts_at=0, ramp_steps=1, productivity_gain=0.25,
        capital_share_increase=0.15))
    m = env.market
    m.sigma_z = 0.0
    capital, labor = m.Kt.copy(), np.array([[m.Lt]])
    before = m.production_output(capital, labor)
    m.update_firm_productivity()
    after = m.production_output(capital, labor)
    np.testing.assert_allclose(after / before, 1.25, rtol=1e-12)
    # Marginal factor prices must still match the changed production function.
    eps = 1e-5
    numerical_wage = (m.production_output(capital, labor * (1 + eps))
                      - m.production_output(capital, labor * (1 - eps))) / (2 * eps * labor)
    numerical_return = (m.production_output(capital * (1 + eps), labor)
                        - m.production_output(capital * (1 - eps), labor)) / (2 * eps * capital)
    np.testing.assert_allclose(numerical_wage, (1 - m.alpha) * after / labor, rtol=1e-8)
    np.testing.assert_allclose(numerical_return, m.alpha * after / capital, rtol=1e-8)
    m.update_firm_productivity()
    np.testing.assert_array_equal(m.production_output(capital, labor), after)
    env.reset()
    assert m.alpha == env._base_alpha
    np.testing.assert_array_equal(m.Zt, m.Zt_init)
    return {"reference_output_multiplier": float((after / before).item()),
            "factor_price_derivatives": "pass", "no_double_compounding": "pass",
            "reset_restores_base_technology": "pass"}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--upstream", type=Path, required=True)
    p.add_argument("--out", type=Path, default=HERE / "results")
    p.add_argument("--steps", type=int, default=20)
    p.add_argument("--households", type=int, default=512)
    args = p.parse_args()
    if args.steps < 16 or args.households < 10:
        p.error("At least 16 steps and 10 households are required for this verification")
    upstream, out = args.upstream.resolve(), args.out.resolve()
    commit = subprocess.check_output(["git", "-C", str(upstream), "rev-parse", "HEAD"], text=True).strip()
    if commit != UPSTREAM_COMMIT:
        raise RuntimeError(f"Expected pinned upstream {UPSTREAM_COMMIT}, found {commit}")
    subprocess.run(["git", "-C", str(upstream), "diff", "--exit-code", "HEAD", "--",
                    "entities", "env", "cfg", "agents/saez.py", "agents/data", "utils/config.py"], check=True)
    sys.path.insert(0, str(upstream))
    from env.env_core import EconomicSociety
    from adapter import FutureEconomicSociety, FutureTechnology
    scenarios = {
        "upstream_unchanged": FutureTechnology(),
        "productivity_only": FutureTechnology(enabled=True),
        "productivity_and_capital_bias": FutureTechnology(enabled=True, capital_share_increase=0.15),
    }
    result = {"upstream_repository": "https://github.com/Miracle1207/EconGym",
              "upstream_commit": commit, "households": args.households,
              "maximum_steps": args.steps, "seeds": [1, 2, 3],
              "python": sys.version, "packages": {
                  k: importlib.metadata.version(k) for k in ["numpy", "pandas", "gymnasium", "omegaconf"]},
              "policy_income_tax_rates": POLICIES, "scenarios": {k: vars(v) for k, v in scenarios.items()},
              "checks": {}, "runs": []}
    # Upstream paths for data/config are relative to the working directory.
    with contextlib.chdir(upstream):
        parity_steps = 0
        for seed in result["seeds"]:
            native_rows, native_states = run(EconomicSociety, seed, 0.27, args.households, args.steps)
            off_rows, off_states = run(FutureEconomicSociety, seed, 0.27, args.households, args.steps)
            assert native_states == off_states and native_rows == off_rows
            parity_steps += len(native_states)
        result["checks"]["disabled_matches_upstream_steps"] = parity_steps
        result["checks"].update(mechanism_checks(config(args.households, args.steps)))
        for scenario, spec in scenarios.items():
            for policy, tax in POLICIES.items():
                for seed in result["seeds"]:
                    rows, states = run(lambda cfg: FutureEconomicSociety(cfg, spec), seed, tax,
                                       args.households, args.steps)
                    result["runs"].append({"scenario": scenario, "policy": policy,
                                           "seed": seed, "completed_steps": len(rows),
                                           "ended_before_horizon": len(rows) < args.steps,
                                           "rows": rows, "state_fingerprints": states})
        for policy in POLICIES:
            for seed in result["seeds"]:
                matched = [r for r in result["runs"] if r["policy"] == policy and r["seed"] == seed]
                assert all(r["rows"][:4] == matched[0]["rows"][:4] for r in matched)
        result["checks"]["matched_before_technology_onset"] = True
    out.mkdir(parents=True, exist_ok=True)
    (out / "verification.json").write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(json.dumps({"output": str(out / "verification.json"), "checks": result["checks"],
                      "runs": len(result["runs"]), "early_endings": sum(r["ended_before_horizon"] for r in result["runs"])}, indent=2))


if __name__ == "__main__":
    main()
