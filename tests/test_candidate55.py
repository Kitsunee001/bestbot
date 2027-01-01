"""Audit 55's offline candidate: losers off, every safety limit as live, and nothing in the bot reads it."""
import json
from pathlib import Path

from bot import shared_config as SC

ROOT = Path(__file__).resolve().parents[1]
CAND = json.loads((ROOT / "config/experimental/audit55_candidate.json").read_text())


def test_losers_are_off_and_the_rest_adds_up():
    s = CAND["strategies"]
    assert all(v["enabled"] == (v["verdict"] == "KEEP") and (v["enabled"] or v["why"]) for v in s.values())
    assert sum(v["verdict"] == "REMOVE" for v in s.values()) == 4
    on = sorted(v["share"] for v in s.values() if v["enabled"])
    c = CAND["settings"]
    assert on == sorted([c["btc_weight"], *c["alt_coins"].values(), 0.4]) and abs(sum(on) - 1) < 1e-9


def test_settings_are_usable_and_no_limit_is_looser_than_live():
    live, c = json.loads((ROOT / "config/bot.json").read_text()), CAND["settings"]
    assert SC.problem(c) is None
    assert all(c["limits"][k] <= live["limits"][k] for k in SC.CAPS)
    assert c["btc_leverage"] == 1 and c["us100_exits"] == "bracket" and c["us100_gap_filter"] is True


def test_nothing_in_the_bot_reads_it():
    files = [ROOT / "bestbot.py", *(p for d in ("bot", "bestbot_core", "phone", "tools", "deploy") for p in (ROOT / d).rglob("*.py"))]
    assert not [f.name for f in files if "audit55_candidate" in f.read_text(encoding="utf-8")]
