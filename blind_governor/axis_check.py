"""Admission test of the power axis on v7, before the panel of the main evaluation is frozen.

mechanism_panel tested ownership, wage and demand. The sealed v5.1 panel also varied the
power limit, which was never tested. This runs the same search and pass criteria on that axis
alone. Development seeds only, no model calls, nothing outside this folder is written.

    ENGINE=env_v7 EVALS=800 python3.12 -B -m blind_governor.axis_check
"""

from pathlib import Path

from env_v4.scenarios import LEVELS
from mechanism_panel import scenarios

# Written before the run. More power lets more firms automate, so machines can bear a higher tax.
scenarios.AXES = {"power": ("energy_weeks", *LEVELS["energy_weeks"])}
scenarios.PREDICTION = {"power": ("p_unmanned", 1)}

from mechanism_panel import admission  # noqa: E402  reads the axes above at import

admission.OUT = Path(__file__).resolve().parent / "axis_power"
SEEDS = list(range(6550200, 6550208))  # 8 pairs, as for each axis in mechanism_panel
admission.META, admission.CASES = scenarios.tasks(SEEDS)

if __name__ == "__main__":
    admission.main()
