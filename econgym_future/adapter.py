"""Small production-mechanism extension of the pinned EconGym simulator.

Import after adding the upstream checkout to sys.path. No upstream files change.
This is a mechanism prototype, not a calibrated model of AI or a benchmark.
"""
from dataclasses import dataclass
from types import MethodType

import numpy as np
from env.env_core import EconomicSociety


@dataclass(frozen=True)
class FutureTechnology:
    enabled: bool = False
    starts_at: int = 4  # zero-based step; the first four steps remain unchanged
    ramp_steps: int = 12
    productivity_gain: float = 0.25
    capital_share_increase: float = 0.0

    def __post_init__(self):
        if self.starts_at < 0 or self.ramp_steps <= 0:
            raise ValueError("Technology onset must be nonnegative and ramp positive")
        if not np.isfinite(self.productivity_gain) or self.productivity_gain <= -1:
            raise ValueError("Productivity must remain strictly positive")
        if not np.isfinite(self.capital_share_increase):
            raise ValueError("Capital-share change must be finite")

    def fraction(self, step):
        return float(np.clip((step - self.starts_at + 1) / self.ramp_steps, 0, 1))


class FutureEconomicSociety(EconomicSociety):
    """Keep upstream step, household, government, bank and reward code intact.

Only the market's technology-update hook changes. The upstream production and
factor-price equations both see the new Z and alpha, avoiding mismatched wages.
"""

    def __init__(self, cfg, future=FutureTechnology()):
        self.future = future
        super().__init__(cfg)
        self._base_alpha = float(self.market.alpha)
        target = self._base_alpha + future.capital_share_increase
        if not 0 < target < 1:
            raise ValueError("Final capital elasticity must lie strictly between 0 and 1")
        # This first prototype supports one competitive sector, not oligopoly.
        if self.market.type != "perfect" or self.market.firm_n != 1:
            raise ValueError("Prototype requires a single competitive sector")
        self._upstream_technology_update = self.market.update_firm_productivity
        self._reset_technology_state()
        self.market.update_firm_productivity = MethodType(
            lambda market: self._update_technology(), self.market
        )

    def _reset_technology_state(self):
        self._base_productivity = self.market.Zt.copy()
        # Fixed reference quantities preserve the output level at the reference
        # K/L when alpha changes; otherwise changing measurement units changes
        # the apparent productivity shock.
        self._reference_ratio = self.market.Kt.copy() / self.market.Lt
        if np.any(self._reference_ratio <= 0):
            raise ValueError("Initial capital and labor must be positive")
        self.current_productivity_multiplier = 1.0
        self.current_technology_fraction = 0.0

    def _update_technology(self):
        if not self.future.enabled:
            self._upstream_technology_update()
            return
        # Draw exactly the same upstream shock, without compounding our added
        # multiplier a second time on the next step.
        self.market.Zt = self._base_productivity.copy()
        self._upstream_technology_update()
        self._base_productivity = self.market.Zt.copy()
        fraction = self.future.fraction(self.step_cnt)
        alpha = self._base_alpha + fraction * self.future.capital_share_increase
        multiplier = 1 + fraction * self.future.productivity_gain
        self.market.alpha = alpha
        self.market.Zt = (
            self._base_productivity * multiplier
            * self._reference_ratio ** (self._base_alpha - alpha)
        )
        self.current_productivity_multiplier = multiplier
        self.current_technology_fraction = fraction

    def reset(self, **custom_cfg):
        initialized = hasattr(self, "_base_alpha")
        if initialized:
            self.market.alpha = self._base_alpha
        obs = super().reset(**custom_cfg)
        if initialized:
            self._reset_technology_state()
        return obs
