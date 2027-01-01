"""BestBot's bot layer: profile sizes, leverage texts, no orders without a console, paper results."""
import io
import json
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from bestbot_core import live, paper


def test_profile_sizes_follow_weights_and_leverage():
    profs = json.loads((ROOT / "config" / "profiles.json").read_text())["profiles"]
    for name, p in profs.items():
        s = live.settings(name, 200.0)
        assert s["btc_usd"] == pytest.approx(200 * p["w_btc"] * p["lev_btc"])
        assert s["us100_usd"] == pytest.approx(200 * (1 - p["w_btc"]) * p["lev_us"])
    with pytest.raises(SystemExit):
        live.settings("reckless")


def test_alert_texts_state_leverage_and_margin():
    from bot import alerts as A
    orig = (A.btc_message, A.us100_message, A.us100_stop_setting)
    try:
        live.patch_alerts(A, {"lev_btc": 2, "lev_us": 5, "us_stop_sigma": 1.0, "max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}})
        b = {"date": "2026-12-05", "share": 0.5, "close": 60000.0, "long": ["x"] * 5, "short": []}
        assert "At 2:1 leverage (margin about $25.00)." in A.btc_message(0.0, b, 100.0)[1]
        small = {**b, "share": 4 / 9}                                      # $4 of $9: below one 0.0001 BTC step ($6)
        assert A.btc_message(0.0, small, 9.0)[0] == "Bitcoin: no trade at your size (trend 44%, was 0%)"
        title, body = A.btc_message(0.0, {**b, "share": 5 / 9}, 9.0)       # most rules long: the smallest order
        assert title == "Bitcoin: BUY up to 56% (was 0%)" and "hold 0.0001 BTC in total (about $6.00)" in body
        title, body = A.btc_message(1.0, {**b, "share": 4 / 9}, 9.0)       # a SELL below one step: sell it all
        assert title == "Bitcoin: SELL down to 44% (was 100%)" and "hold none (sell any you have)" in body
        info = {"time": "10:30", "price": 600.0, "upper": 598.0, "lower": 590.0, "average": 595.0, "sigma": 0.005}
        body = A.us100_message(0, 1, info, 200.0, 1.0)[1]
        assert "Position worth $200 at 5:1 leverage (margin about $40.00)." in body and "Protective stop" in body
        assert A.us100_stop_setting() == 1.0
    finally:
        A.btc_message, A.us100_message, A.us100_stop_setting = orig


def test_orders_need_a_console(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    with pytest.raises(SystemExit, match="console"):
        live.run([], execute=True)


def test_paper_results_start_flat(tmp_path, monkeypatch):
    monkeypatch.setattr(paper, "LOG", tmp_path / "runs.jsonl")            # keep the real paper log untouched
    # a start after all saved data (real paper days exist since 2026-12-07, so a fixed past date no longer works)
    monkeypatch.setattr(paper, "START", pd.Timestamp("2099-01-05"))
    out = paper.compute(100.0, refresh=False, now=pd.Timestamp("2099-01-05 08:00", tz="America/New_York"))
    assert set(out["profiles"]) == set(paper.profiles())
    for s in out["profiles"].values():
        assert s["days"] == 0 and s["value_usd"] == 100.0
    assert out["us_missing"] == []


def test_minimum_step_notes():
    assert "hold 0.0003 BTC in total (about $13.89)" in live.btc_lot_note(14.0, 46289.0)
    assert "hold none (sell any you have)" in live.btc_lot_note(3.0, 46289.0)     # also right on a SELL
    assert live.btc_lot_note(0.0, 46289.0) == ""
    assert "skip this trade" in live.us_lot_note(18.0, 654.55, 3.0)          # one lot is about $26.90
    note = live.us_lot_note(40.0, 654.55, 3.0)
    assert "0.001 US Tech 100 contract (about $26.90)" in note and "under about 8 points" in note


class FakeAPI:
    def __init__(self, bid, offer):
        self.snap = {"bid": bid, "offer": offer}

    def market(self, epic):
        return {"snapshot": self.snap}


class FakeEx:
    def __init__(self, bid, offer, held=0.0):
        self.cfg, self.api, self.held = {"epics": {"us100": "US100", "bitcoin": "BTCUSD"}}, FakeAPI(bid, offer), held

    def holdings(self, epic):
        return self.held, []


def test_spread_filter_blocks_entries_but_never_exits():
    from bot import alerts as A
    calls, orig = [], A.trade
    live._ORIG["trade"] = lambda ex, key, name, target, usd, reason, stop_frac=None: calls.append((key, target))
    try:
        live.spread_filter(A, {"max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}})
        A.trade(FakeEx(26900.0, 26910.0), "us100", "US", 1, 30.0, "entry")      # 3.7 bp: too wide
        A.trade(FakeEx(26900.0, 26905.0), "us100", "US", -1, 30.0, "entry")     # 1.9 bp: fine
        A.trade(FakeEx(26900.0, 26950.0), "us100", "US", 0, 30.0, "exit")       # exits always go through
        A.trade(FakeEx(46000.0, 46400.0), "bitcoin", "BTC", 0.5, 14.0, "buy")   # 87 bp: no new bitcoin
        A.trade(FakeEx(46000.0, 46400.0, held=1.0), "bitcoin", "BTC", 0.5, 14.0, "sell")   # a reduction goes through
        assert calls == [("us100", 0), ("us100", -1), ("us100", 0), ("bitcoin", 0.5)]
    finally:
        A.trade = orig
        live._ORIG.pop("trade", None)


def test_one_copy_at_a_time_and_clean_stop(tmp_path, monkeypatch):
    import os
    import types
    monkeypatch.setattr(live, "LOCK", tmp_path / "bestbot.lock")
    monkeypatch.setattr(live, "STOP", tmp_path / "STOP")
    live.LOCK.write_text(json.dumps({"pid": os.getppid()}))                   # another live process holds it
    with pytest.raises(SystemExit, match="already running"):
        live.acquire("alerts")
    live.LOCK.write_text(json.dumps({"pid": 2 ** 22 + 12345}))                # a dead process: the lock is stale
    live.acquire("alerts")
    assert json.loads(live.LOCK.read_text())["pid"] == os.getpid() and live.running() is None
    live.release()
    assert not live.LOCK.exists()
    saved = []
    fake = types.SimpleNamespace(save_state=lambda st: saved.append(st))
    live._ORIG.pop("save_state", None)
    try:
        live.stop_on_request(fake)
        fake.save_state({"a": 1})
        live.STOP.write_text("stop")
        with pytest.raises(KeyboardInterrupt):
            fake.save_state({"a": 2})
        assert not live.STOP.exists() and len(saved) == 2
        fake.save_state({"a": 3})                                             # the stop is consumed once
    finally:
        live._ORIG.pop("save_state", None)


def test_scheduled_runs_take_no_lock_and_allow_late_alerts(monkeypatch, tmp_path):
    from bot import alerts as A
    monkeypatch.setattr(live, "LOCK", tmp_path / "bestbot.lock")
    monkeypatch.setattr(live, "STOP", tmp_path / "STOP")
    monkeypatch.setattr(live, "RUNS", tmp_path / "runs.jsonl")
    monkeypatch.setenv("BESTBOT_SCHEDULED", "1")
    from bestbot_core import brackets, intents
    monkeypatch.setattr(intents, "FILE", tmp_path / "trades.json")
    monkeypatch.setattr(brackets, "bracket_order", brackets.bracket_order)     # intents.install wraps it
    seen = {}
    orig = {k: getattr(A, k) for k in ("main", "LATE", "btc_message", "us100_message", "us100_stop_setting", "trade",
                                       "save_state", "us100_pass", "btc_pass", "btc_target")}
    send = A.Alerts.send
    try:
        monkeypatch.setattr(A, "main", lambda args: seen.update(args=args, lock=live.LOCK.exists(), late=A.LATE))
        live.run(["--once"])
        assert seen["args"][-1] == "--once" and not seen["lock"]
        assert seen["late"] == pd.Timedelta(minutes=live.SCHEDULED_LATE_MIN)
        rec = json.loads(live.RUNS.read_text().splitlines()[-1])          # the run's record, kept out of logs/
        assert rec["error"] is None and rec["start"] <= rec["end"]
    finally:
        for k, v in orig.items():
            setattr(A, k, v)
        A.Alerts.send = send


def test_rebuild_keeps_the_exe_settings(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("bestbot_build", ROOT / "tools" / "build_exe.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "capital.json").write_text('{"mode": "live"}')
    (tmp_path / "config" / "bot.json").write_text("{}")     # shared: an old copy put back would block every new position
    got = build.read_settings(tmp_path)
    assert got == {"config/capital.json": b'{"mode": "live"}'}


def test_rebuild_deletes_nothing_when_the_folder_is_in_use(tmp_path, monkeypatch):
    import importlib.util
    spec = importlib.util.spec_from_file_location("bestbot_build", ROOT / "tools" / "build_exe.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    app = tmp_path / "BestBot"
    (app / "config").mkdir(parents=True)
    (app / "config" / "bot.json").write_text("{}")
    real = Path.rename

    def locked(self, target):                       # what Windows does while a file or console is open in it
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "rename", locked)
    with pytest.raises(SystemExit, match="Nothing was deleted"):
        build.clear(app)
    assert (app / "config" / "bot.json").exists()
    monkeypatch.setattr(Path, "rename", real)
    (tmp_path / "BestBot.old").mkdir()              # a leftover from an earlier build
    build.clear(app)
    assert not app.exists() and not (tmp_path / "BestBot.old").exists()


def test_alerts_give_the_stop_in_index_points():
    from bot import alerts as A
    orig = (A.btc_message, A.us100_message, A.us100_stop_setting)
    try:
        live.patch_alerts(A, {"lev_btc": 2, "lev_us": 5, "us_stop_sigma": 1.0,
                              "max_spread_bp": {"us100": 3.0, "bitcoin": 50.0}})
        info = {"time": "10:30", "price": 654.55, "upper": 650.0, "lower": 640.0, "average": 648.0, "sigma": 0.0043}
        body = A.us100_message(0, 1, info, 40.0, 1.0)[1]
        assert "set the stop-loss about 116 points from your entry (0.43%)" in body
        assert "stop-loss about" not in A.us100_message(0, 1, info, 18.0, 1.0)[1]      # below one lot: skip, no stop
    finally:
        A.btc_message, A.us100_message, A.us100_stop_setting = orig


def test_an_alert_never_reads_like_a_refused_trade_or_a_sale_of_nothing():
    """28 December 2026: "Ether: SELL down to 0% (was 11%)" with no ether held, ending in "Unvalidated strategy"."""
    from bestbot_core import altcoins, events
    from bot import alerts as A
    t = {"share": 0.0, "close": 1578.0, "date": "2026-12-27", "long": []}
    title, body = altcoins.coin_message("ETH-USD", 1 / 9, t, 1.5)
    assert title.startswith("Ether: nothing to sell at your size") and "leverage setting as it is" in body
    assert altcoins.coin_message("ETH-USD", 5 / 9, t, 1.5)[0].startswith("Ether: SELL")            # one smallest order was held
    for foot in (A.FOOT, altcoins.FOOT, events.FOOT):
        assert "nvalidated" not in foot and "not an error" in foot
