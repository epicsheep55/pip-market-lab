"""Pip. The public edition defaults to the offline tutorial. Wallet entry points are disabled."""
from __future__ import annotations

import argparse
import asyncio
import json
import multiprocessing as mp
import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

from core.storage import Busy, exclusive, locked, read

ROOT = Path(__file__).resolve().parent
STATE = ROOT / "runtime" / "mainnet"
OPTIONS = ("ENABLE_GROK_REVIEW", "XAI_API_KEY", "XAI_MODEL", "ENABLE_X_SOCIAL",
           "X_BEARER_TOKEN", "X_DAILY_POST_LIMIT", "ENABLE_X_EXPORT", "ENABLE_TELEGRAM_EXPORT",
           "ENABLE_WEIR", "WEIR_API_KEY", "ENABLE_TELEGRAM_BOT", "TELEGRAM_BOT_TOKEN",
           "TELEGRAM_CHAT_IDS", "TELEGRAM_CONSENT_CONFIRMED", "ENABLE_TELEGRAM_PUBLIC", "SOLANA_RPC_URL",
           "CREATOR_RPC_URL", "ENABLE_GMGN", "GMGN_API_KEY", "GMGN_MAX_REQUESTS_PER_MINUTE",
           "PIP_SHRINE_ENABLED")
WALLET_COMMANDS = ("setup-wallet", "balance", "backup", "verify-backup", "restore-wallet", "gas",
                   "arm", "arm-balance", "arm-market", "disarm", "reconcile")


def configure(*, wallet=False):
    from dotenv import dotenv_values
    # Explicit path only. Never load a wallet secret from a file or parent environment here.
    cfg = dotenv_values(ROOT / ".env", interpolate=False)
    if (cfg.get("MODE", "watch") or "").lower() != "watch":
        raise ValueError("The background scanner runs in MODE=watch. Use a separate wallet session to authorize swaps.")
    for key in OPTIONS:
        value = "" if wallet and key != "SOLANA_RPC_URL" else (cfg.get(key) or "").strip()
        if value:
            os.environ[key] = value
        else:
            os.environ.pop(key, None)


def running():
    return locked(STATE / "guardian.lock") or locked(STATE / "supervisor.lock")


def _scanner_ready() -> bool:
    """Even recent, matching snapshots can survive a sudden shutdown."""
    from core.health import health
    view = health(STATE)
    return (view["connected"] and view["workers_online"] == 12
            and all(locked(STATE / name) for name in
                    ("guardian.lock", "supervisor.lock", "worker.lock"))
            and not (STATE / "STOP").exists())


def started(launch: float, guard: dict, info: dict, worker: dict) -> bool:
    # On Windows the virtual-env launcher and the actual Python process can
    # have different PIDs. Match both heartbeats and the new generation instead.
    return bool(guard.get("state") == "running" and info.get("state") == "running"
                and all(type(d.get("started_at")) in (float, int) and d["started_at"] >= launch
                        for d in (guard, info))
                and guard.get("pid") and guard["pid"] == info.get("guardian_pid")
                and info.get("pid") and guard.get("supervisor_pid") == info["pid"]
                and guard.get("guardian_id") and guard["guardian_id"] == info.get("guardian_id")
                and info.get("run_id") and info["run_id"] == worker.get("run_id")
                and info.get("worker_pid") and worker.get("pid") == info["worker_pid"]
                and type(worker.get("progress_at")) in (float, int) and worker["progress_at"] >= launch
                and info.get("online") == 12 and worker.get("paper") is False)


def start(interval: int, limit: int, *, respect_stop=False) -> bool:
    from dashboard.server import dashboard_url
    STATE.mkdir(exist_ok=True, parents=True)
    stop_path = STATE / "STOP"
    with exclusive(STATE / "launch.lock"):
        was_stopped = stop_path.exists()
        if respect_stop and was_stopped:
            print("A manual stop is still in effect. Open Pip explicitly to resume.")
            return False
        if running() or locked(STATE / "worker.lock"):
            # A survivor of an interrupted shutdown can hold a single lock.
            # Allow one supervisor heartbeat, without taking over or spawning.
            for attempt in range(9):
                if attempt:
                    time.sleep(.25)
                if stop_path.exists():
                    print("Scanner is stopping. Wait for shutdown before opening it again.")
                    return False
                if _scanner_ready():
                    print("Existing scanner confirmed. 12 independent voters are online.")
                    return True
            print("Existing scanner readiness not confirmed. Check Health before opening Pip again.")
            return False
        if locked(STATE / "execution.lock"):
            print("Close the existing wallet session before restarting the scanner.")
            return False
        (STATE / "DISARM").touch()
        previous_id = read(STATE / "guardian.json").get("guardian_id")
        if was_stopped and not respect_stop:
            stop_path.unlink(missing_ok=True)
        if stop_path.exists():
            print("Scanner stopped before launch.")
            return False
        flags = {}
        if os.name == "nt":
            flags["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            flags["start_new_session"] = True
        args = [sys.executable, "-B", "-X", "utf8", str(ROOT / "main.py"), "supervise",
                "--interval", str(interval), "--limit", str(limit), "--preserve-stop"]
        launched = time.time()
        try:
            child = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **flags)
        except OSError as exc:
            if was_stopped:
                stop_path.touch()
            print(f"Unable to launch the scanner ({type(exc).__name__}). Swaps remain disabled.")
            return False
        for _ in range(260):
            info = read(STATE / "supervisor.json")
            guard = read(STATE / "guardian.json")
            worker_info = read(STATE / "status.json")
            if stop_path.exists():
                print("Scanner stopped during launch.")
                return False
            if child.poll() is not None:
                if was_stopped and not running() and not locked(STATE / "worker.lock"):
                    stop_path.touch()
                break
            new_guardian = bool(guard.get("guardian_id") and guard["guardian_id"] != previous_id
                                and guard["guardian_id"] == info.get("guardian_id"))
            if new_guardian and started(launched, guard, info, worker_info) and _scanner_ready():
                print(f"Guardian {guard['pid']} with supervisor {info['pid']}. 12 independent voters ready. Watch only.")
                print(dashboard_url(STATE) or "Local web port unavailable. Use 'dashboard'.")
                return True
            if (new_guardian and type(info.get("started_at")) in (int, float)
                    and info["started_at"] >= launched and type(info.get("restarts")) is int
                    and info["restarts"] >= 2):
                print("Worker is restarting. Check runtime/mainnet/worker_errors.jsonl.")
                return False
            time.sleep(.15)
    print("Startup not confirmed. Check guardian_events.jsonl, supervisor_errors.jsonl and "
          "progress.jsonl in runtime/mainnet.")
    return False


def stop() -> bool:
    STATE.mkdir(parents=True, exist_ok=True)
    (STATE / "DISARM").touch()
    if locked(STATE / "execution.lock"):
        from live.session import disarm
        disarm(STATE)
    (STATE / "STOP").touch()
    with exclusive(STATE / "launch.lock"):
        if not running() and not locked(STATE / "worker.lock"):
            print("Scanner is already stopped.")
            return True
        (STATE / "STOP").touch()
        for _ in range(130):
            if not running() and not locked(STATE / "worker.lock"):
                print("Stopped. Market history is saved.")
                return True
            time.sleep(.2)
        print("Stop requested. Waiting for the current scan to close.")
        return False


async def demo(state: Path):
    """One offline round trip through two profit tiers and a trailing stop."""
    from core.pipeline import Pipeline
    from core.portfolio import Portfolio
    from data.mock import demo_batch
    with exclusive(state / "worker.lock"):
        ledger = Portfolio(None, "mock")
        pipe = Pipeline(state, ledger)
        now = time.time()
        for i in range(4):
            stamp = now + (i - 3) * 60
            await pipe.process(demo_batch(i, stamp), now=stamp)
        pipe.event("Replay finished. Fictional fills only.")
        pipe.publish("complete")
        return pipe.status


async def once(state: Path, limit: int):
    """Isolated live-data dry run. Never writes to the supervised ledger."""
    from core.pipeline import Pipeline
    from core.portfolio import Portfolio
    from data.feeds import MarketFeeds
    with exclusive(state / "worker.lock"):
        pipe = Pipeline(state, Portfolio(None))
        async with MarketFeeds() as feeds:
            await pipe.live_cycle(feeds, limit=limit)
        pipe.publish("complete")
        return pipe.status


def snapshot(state: Path, as_json: bool):
    from dashboard.cli_monitor import monitor
    status = read(state / "status.json")
    info = read(state / "supervisor.json")
    if as_json:
        print(json.dumps({**status, "supervisor": info, "guardian": read(state / "guardian.json")},
                         ensure_ascii=True, allow_nan=False))
    elif not status:
        print("No scan yet. Start the engine with 'python main.py start'.")
    else:
        monitor(state, once=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Pip • Solana market monitor • 12 voters and an independent supervisor",
                                 allow_abbrev=False)
    ap.add_argument("command", choices=["start", "supervise", "dashboard", "status", "stop",
                                       "demo", "once", "run", "web", "connect-gmgn", "export-ledger",
                                       "health", "resume", "tutorial", *WALLET_COMMANDS], nargs="?", default="tutorial")
    ap.add_argument("--interval", default=30, type=int, help="target seconds between scan starts, 30 to 300")
    ap.add_argument("--preserve-stop", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--limit", default=3, type=int, help="candidates per batch, 1 to 6")
    ap.add_argument("--once", action="store_true", help="one dashboard frame")
    ap.add_argument("--demo", action="store_true", help="offline simulation, separate from live feed")
    ap.add_argument("--json", action="store_true", help="machine-readable status for status/demo/once")
    args = ap.parse_args(argv)
    if args.command in WALLET_COMMANDS and args.command != "disarm":
        ap.error("Wallet commands are disabled in this public research edition.")
    if args.command == "disarm" and (args.demo or args.once or args.json):
        ap.error("Use disarm without additional actions.")
    cmd = "demo" if args.demo else args.command
    if cmd == "tutorial":
        from examples.flip12 import main as tutorial
        tutorial()
        return 0
    from dashboard.cli_monitor import monitor
    from dashboard.server import dashboard_url
    if not 30 <= args.interval <= 300 or not 1 <= args.limit <= 6:
        ap.error("Use --interval 30..300 and --limit 1..6")
    if cmd == "stop":
        return 0 if stop() else 1
    if cmd == "connect-gmgn":
        from data.local_access import setup_window
        return setup_window()
    if cmd == "export-ledger":
        from live.ledger import export_command
        return export_command()
    if cmd == "health":
        from core.health import health
        view = health(STATE)
        print(json.dumps(view, ensure_ascii=False, allow_nan=False, indent=2))
        return 0 if view["healthy"] else 1
    if cmd == "disarm":
        from live.session import wallet_command
        return wallet_command(STATE, cmd)
    if cmd in ("start", "supervise", "run", "once", "web", "resume"):
        configure()
    if cmd in ("start", "resume", "run", "web"):
        if not start(args.interval, args.limit, respect_stop=cmd == "resume"):
            return 1
        if cmd == "run":
            monitor(STATE, once=args.once or not sys.stdout.isatty())
        elif cmd == "web":
            url = dashboard_url(STATE)
            if url:
                print(url)
                webbrowser.open(url)
            else:
                sys.exit("Web view unavailable. Use python main.py dashboard instead.")
    elif cmd == "supervise":
        from core.guardian import Guardian
        if running():
            raise Busy("Already running")
        Guardian(STATE, args.interval, args.limit, watch_spot=True).run(preserve_stop=args.preserve_stop)
    elif cmd == "dashboard":
        monitor(STATE, once=args.once)
    elif cmd == "status":
        snapshot(STATE, args.json)
    elif cmd in ("demo", "once"):
        state = STATE.parent / cmd
        asyncio.run(demo(state) if cmd == "demo" else once(state, args.limit))
        snapshot(state, args.json)
    return 0


if __name__ == "__main__":
    mp.freeze_support()
    try:
        sys.exit(main())
    except Busy:
        sys.exit("This session already has a writer. Use 'status' or 'dashboard'.")
    except ValueError as exc:
        sys.exit(str(exc))
