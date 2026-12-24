"""The one configuration (2026-12-23): config/bot.json on the repository's main branch. The hosted bot reads it and
publishes it with the orders (state/trades.json), the phone app takes its limits from there, and the PC compares its own
copy with it. Any difference blocks new positions, with the reason; closing always goes through.

Before this, the PC app planned with $7, the hosted bot with $20, the phone had its limits written in its code, and the
exit time was 16:00 in one place and 15:30 in another. Each computer still decides alone about demo or real money and
about automatic orders (config/capital.json, the phone's switch): these must never arrive over the network.
Standard library only: the phone app contains this file.
"""
from __future__ import annotations

import hashlib
import json

SCHEMA = 1                                  # raise it when a field changes meaning: older apps then open nothing
FIELDS = ("schema", "revision", "account_usd", "profile", "btc_leverage", "btc_weight", "alt_coins", "us100_gap_filter",
          "us100_exits", "us100_target_r", "us100_exit_time", "max_spread_bp", "epics", "limits")
CAPS = ("max_order_usd", "max_total_usd", "daily_loss_stop", "max_trade_risk_usd", "max_btc_stress_loss_usd")
OTHER = ("rebalance_min_usd", "stop_slippage_bp", "fx_fee_pct", "btc_stress_drop_pct")
URL = "https://raw.githubusercontent.com/Kitsunee001/bestbot/main/config/bot.json"


def fingerprint(cfg: dict) -> str:
    """12 characters that change with any shared field."""
    text = json.dumps({k: cfg.get(k) for k in FIELDS}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def published(cfg: dict) -> dict:
    """What the hosted bot sends with the orders."""
    return {**{k: cfg.get(k) for k in FIELDS}, "fingerprint": fingerprint(cfg)}


def flat(cfg: dict) -> dict:
    out = {}
    for k in FIELDS:
        v = cfg.get(k)
        out.update({f"{k}.{x}": y for x, y in v.items()} if isinstance(v, dict) else {k: v})
    return out


def problem(cfg: dict | None) -> str | None:
    """Why this configuration can't be used, or None."""
    if not cfg:
        return "the hosted bot published no shared configuration (an older version runs there)"
    if cfg.get("schema") != SCHEMA:
        return f"the shared configuration is version {cfg.get('schema')} and this app understands {SCHEMA}: update the app"
    if cfg.get("fingerprint", fingerprint(cfg)) != fingerprint(cfg):
        return "the shared configuration is damaged (its fingerprint doesn't match)"
    lim = cfg.get("limits") or {}
    bad = [k for k in CAPS + OTHER if isinstance(lim.get(k), bool) or not isinstance(lim.get(k), (int, float)) or lim[k] < 0]
    bad += [k for k in CAPS if k not in bad and lim[k] <= 0]            # 0 would switch that limit off
    if not isinstance(cfg.get("account_usd"), (int, float)) or cfg["account_usd"] <= 0:
        bad.append("account_usd")
    return f"the shared configuration has no usable {', '.join(bad)}" if bad else None


def differences(mine: dict, theirs: dict) -> list[str]:
    a, b = flat(mine), flat(theirs)
    return [f"{k}: {a.get(k)} here, {b.get(k)} in the shared one" for k in sorted({*a, *b}) if a.get(k) != b.get(k)]


def limits(cfg: dict, own: dict) -> dict:
    """The shared limits; a cap this computer or app sets lower stays lower."""
    lim = cfg.get("limits") or {}
    return {**{k: lim[k] for k in OTHER if k in lim},
            **{k: min(float(lim[k]), float(own[k])) if k in own else lim[k] for k in CAPS if k in lim}}


def against_main(mine: dict, get) -> str | None:
    """Why this computer's copy may open nothing: it isn't the one on the main branch, or that can't be read."""
    try:
        r = get(URL, timeout=10)
        r.raise_for_status()
        theirs = r.json()
    except Exception as e:                                              # noqa: BLE001 (any failure blocks new risk)
        return f"the shared configuration can't be read ({type(e).__name__})"
    diff = differences(mine, theirs)
    return problem(theirs) or (f"this computer's config/bot.json isn't the shared one: {'; '.join(diff[:4])}"
                               f"{f' and {len(diff) - 4} more' if len(diff) > 4 else ''}" if diff else None)
