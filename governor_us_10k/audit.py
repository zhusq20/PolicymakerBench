"""Independent settlement checks. Does not call production, matching or pricing."""

import numpy as np


def require(condition, label):
    if not bool(np.all(condition)):
        raise ArithmeticError(label)


def audit(case, row, ledger):
    c, w, x = case["config"], case["world"], ledger
    before, after = x["opening"], x["closing"]
    h, f, a = after["households"], after["firms"], after["providers"]
    b = row["budget"]
    require(len(h["cash"]) == c.adults, "adult count")
    require(len(f["cash"]) == c.firms, "ordinary firm count")
    require(len(a["cash"]) == c.providers, "AI provider count")
    for name in ("households", "firms", "providers"):
        require(after[name]["cash"].dtype.kind == "i", name + " integer cash")
        require(after[name]["cash"] >= 0, name + " negative cash")
    assigned = h["job"] >= 0
    jobs = h["job"][assigned]
    require(len(set(map(int, jobs))) == len(jobs), "two workers occupy one position")
    require(w["worker"][assigned], "nonparticipant hired")
    require(h["skill"][assigned] >= w["job_skill"][jobs], "unqualified hire")
    require((h["qualified"][assigned] & (1 << w["firm_sector"][w["job_firm"][jobs]])) != 0, "wrong occupation")
    require(x["required"][jobs] & ~x["market"]["machine"][jobs], "invalid human position")
    require(len(jobs) == row["employment"] == int(x["human"].sum()), "employment count")
    payroll = np.zeros(c.firms, dtype=np.int64)
    np.add.at(payroll, w["job_firm"][jobs], x["payroll_household"][assigned])
    require(payroll == x["payroll_firm"], "firm-household payroll")
    require(x["payroll_household"][~assigned] == 0, "pay without job")

    expected_household = (before["households"]["cash"] + x["payroll_household"] + x["dividend"]
                          + x["transfer"] + x["rebate"] - x["wage_tax"] - x["owner_tax"] - x["household_spending"])
    require(h["cash"] == expected_household, "each household cash flow")
    expected_firm = (before["firms"]["cash"] - x["firm_dividends"] + x["sales"] + x["aid_firm"]
                    + x["training_grant_firm"] - x["payroll_firm"] - x["machine_bill_firm"]
                    - x["tool_bill_firm"] - x["purchase_tax_firm"] - x["inputs"]
                    - x["tuition_firm"] - x["investment"])
    require(f["cash"] == expected_firm, "each multi-worker firm cash flow")
    expected_provider = (before["providers"]["cash"] - x["provider_dividends"] + x["market"]["receipts"]
                        - x["operating_cost"] + x["subscription"] - x["provider_investment"])
    require(a["cash"] == expected_provider, "each provider cash flow")
    require(f["capital"] == before["firms"]["capital"] - x["firm_depreciation"] - x["firm_writeoff"] + x["investment"], "firm capital")
    require(a["capital"] == before["providers"]["capital"] + x["delivered"] - x["ai_depreciation"] - x["provider_writeoff"], "provider capital")
    require(f["capital"] >= 0, "negative firm capital")
    require(a["capital"] >= 0, "negative provider capital")
    arrived_capacity = np.zeros(c.providers)
    for project in before["providers"]["projects"]:
        if project["due"] == row["q"]:
            arrived_capacity[project["provider"]] += project["capacity"]
    expected_capacity = (before["providers"]["capacity"] + arrived_capacity) * (1 - c.ai_depreciation)
    expected_capacity[a["closed"]] = 0
    require(np.abs(a["capacity"] - expected_capacity) < 1e-8, "capacity requires paid construction")
    require(f["profit"] == x["sales"] + x["aid_firm"] + x["training_grant_firm"]
            - x["payroll_firm"] - x["machine_bill_firm"] - x["tool_bill_firm"]
            - x["purchase_tax_firm"] - x["inputs"] - x["tuition_firm"]
            - x["firm_depreciation"] - x["firm_writeoff"], "firm profit")
    require(a["profit"] == x["market"]["receipts"] - x["operating_cost"]
            - x["ai_depreciation"] - x["provider_writeoff"], "provider profit")
    opening_projects = sum(p["cost"] for p in before["providers"]["projects"])
    closing_projects = sum(p["cost"] for p in a["projects"])
    require(closing_projects == opening_projects + int(x["provider_investment"].sum()) - int(x["delivered"].sum()), "construction cash/stock")
    require(all(row["q"] < p["due"] <= c.quarters and p["cost"] > 0 for p in a["projects"]), "construction completion date")

    require(int(x["dividend"].sum()) == int(x["firm_dividends"].sum() + x["provider_dividends"].sum()), "dividend conservation")
    # The base tax uses already-rounded quarterly payroll; the extra tax uses
    # unrounded weekly pay and is rounded separately. Comparing their sum to
    # .37 * rounded payroll + 1 cent can reject a legal boundary policy by
    # 1.05 cents (maximum rounding envelope: 1.135 cents). Check each legally
    # permitted integer-cent component instead; no cash flow is changed.
    require(x["wage_tax"] == np.rint(c.base_tax * x["payroll_household"]).astype(np.int64), "base wage tax")
    extra_wage_tax_cap = np.rint((.37 - c.base_tax) * x["weekly_pay"] * c.weeks * 100).astype(np.int64)
    require(np.maximum(0, -x["transfer"]) <= extra_wage_tax_cap, "combined wage tax cap")
    require((x["owner_tax"] >= 0) & (x["owner_tax"] <= .238 * x["dividend"] + 1), "combined dividend tax cap")
    transfer_limit = np.where((x["weekly_pay"] == 0) & (w["old"] > 0), np.minimum(450, .5 * w["old"]), 100) * 100 * c.weeks
    require(x["transfer"] <= transfer_limit + 1, "personal support cap")
    require((x["worker_aid"] >= 0) & (x["worker_aid"] <= np.minimum(.15 * x["payroll_household"], 2400 / 52 * c.weeks * 100) + 1), "employer support cap")
    require((x["training_grant_firm"] >= 0) & (x["training_grant_firm"] <= .5 * x["tuition_firm"] + 1), "training support cap")
    require(x["training_grant_firm"].sum() == x["training_grant_household"].sum(), "training grant recipients")
    require(x["trained"].sum() == row["trained"], "actual trainees")
    expected_revenue = int(x["wage_tax"].sum() + x["owner_tax"].sum() + x["purchase_tax_firm"].sum() + np.maximum(0, -x["transfer"]).sum())
    expected_spend = int(np.maximum(0, x["transfer"]).sum() + x["aid_firm"].sum() + x["training_grant_firm"].sum())
    require(b["revenue"] == expected_revenue and b["spending"] == expected_spend, "fiscal receipts and spending")
    require(b["closing_debt"] == b["opening_debt"] + b["interest"] + b["service"] + b["spending"]
            + b["rebate"] + b["subscription"] - b["revenue"], "government balance")
    require(b["closing_debt"] == b["opening_debt"] + b["borrowed"] - b["repaid"], "debt financing")
    require(x["rebate"].sum() == b["rebate"] and x["subscription"].sum() == b["subscription"], "fiscal distributions")
    require(b["subscription"] <= b["surplus"] and b["rebate"] + b["subscription"] == b["surplus"], "no equity overdraft")
    require((a["public_share"] >= 0) & (a["public_share"] <= 1), "public equity share")

    m = x["market"]
    require(m["mix"] >= -1e-8, "negative machine service")
    require(np.abs(m["mix"].sum(axis=0) - m["used"]) < 1e-6, "delivered machine services")
    require(m["used"] <= m["available"] + 1e-6, "provider capacity")
    require(m["used"].sum() <= m["grid"] + 1e-6, "grid capacity")
    require(m["mix"][:, before["providers"]["closed"]] == 0, "closed provider sale")
    require((m["rates"] >= 0) & (m["rates"] <= .10 + 1e-12), "purchase rate cap")
    require(m["levies"] == np.rint(m["bills"] * m["rates"]).astype(np.int64), "machine purchase tax")
    require(x["tool_tax_job"] == np.rint(x["tool_bill_job"] * x["tool_rate"]).astype(np.int64), "collaborative purchase tax")
    require(np.rint(m["mix"] * m["quotes"] * 100).astype(np.int64).sum(axis=1) == m["bills"], "machine invoice")
    require(m["bills"].sum() == m["receipts"].sum() == x["machine_bill_firm"].sum(), "buyer-supplier payments")
    require(m["bills"][m["machine"]] + m["levies"][m["machine"]] < np.rint(m["human_cost"][m["machine"]] * 100), "buyer pays more than labor alternative")
    require(x["sold"] <= x["output"] + .03, "sales without goods")
    require(x["household_spending"].sum() + x["exports"] == x["sales"].sum(), "goods payment counterparties")

    def money_total(state):
        return sum(int(state[k]["cash"].sum()) for k in ("households", "firms", "providers"))

    imports = int(x["inputs"].sum() + x["tool_bill_firm"].sum() + x["tuition_firm"].sum()
                  + x["operating_cost"].sum() + x["investment"].sum() + x["provider_investment"].sum()) + b["service"]
    cash_residual = money_total(after) - money_total(before) - x["exports"] - b["borrowed"] + b["repaid"] + b["interest"] + imports
    require(cash_residual == 0, "economy cash conservation")
    if row["q"] == c.quarters:
        terminal = (money_total(after) + int(f["capital"].sum() + a["capital"].sum()) + closing_projects - after["debt"])
        require(x["settlement"].sum() == terminal, "terminal equity liquidation")
    else:
        require(x["settlement"] == 0, "early liquidation")
    utility = (np.log(np.maximum(100 * c.weeks, x["real_consumption"] + x["settlement"] / row["price_index"]) / (100 * c.weeks))
               + c.leisure_weight * ~assigned - c.switching_cost * x["switched"])
    require(np.max(np.abs(utility - x["utility"])) < 1e-12, "resident utility")
    require(abs(utility.mean() - row["utility"]) < 1e-12, "social welfare")
    return dict(cash_residual_cents=int(cash_residual), adults_checked=c.adults,
                firms_checked=c.firms, providers_checked=c.providers,
                machine_contracts_checked=int(m["machine"].sum()), household_accounts_checked=c.adults)
