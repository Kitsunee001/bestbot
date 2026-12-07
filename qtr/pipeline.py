"""Glue: strategy -> sizing -> engine, plus a config loader shared with the bot."""
from __future__ import annotations

import copy
from dataclasses import asdict
from pathlib import Path

import yaml

from . import strategies as S
from .data import MarketData
from .engine import BacktestResult, CostConfig, EngineConfig, RiskLimits, StopConfig, run_backtest
from .risk import SizingConfig, target_weights

STRATEGY_CLASSES = {
    "tsmom": S.TimeSeriesMomentum,
    "donchian": S.DonchianBreakout,
    "xsmom": S.CrossSectionalMomentum,
    "rsi2": S.RSI2MeanReversion,
    "buyhold": S.BuyAndHold,
}


def run_strategy(strategy: S.Strategy, md: MarketData, sizing: SizingConfig | None = None,
                 engine: EngineConfig | None = None, start=None, end=None,
                 name: str | None = None) -> BacktestResult:
    sig = strategy.generate(md)
    w = target_weights(sig, md, sizing or SizingConfig())
    return run_backtest(md, w, sig.rebalance, sig.strength, engine or EngineConfig(),
                        start=start, end=end, name=name or sig.name)


def build_from_config(cfg: dict, next_session=None):
    """Instantiate (strategy, sizing, engine) from a YAML-style dict."""
    sc = copy.deepcopy(cfg["strategy"])
    cls = STRATEGY_CLASSES[sc.pop("family")]
    if next_session is not None:
        sc["next_session"] = next_session
    strat = cls(**sc)
    sizing = SizingConfig(**cfg.get("sizing", {}))
    e = cfg.get("engine", {})
    engine = EngineConfig(
        initial_capital=e.get("initial_capital", 100_000.0),
        execution=e.get("execution", "next_open"),
        delay_days=e.get("delay_days", 0),
        costs=CostConfig(**e.get("costs", {})),
        stops=StopConfig(**e.get("stops", {})),
        risk=RiskLimits(**e.get("risk", {})),
    )
    return strat, sizing, engine


def load_config(path: str | Path) -> dict:
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def engine_to_dict(e: EngineConfig) -> dict:
    return asdict(e)
