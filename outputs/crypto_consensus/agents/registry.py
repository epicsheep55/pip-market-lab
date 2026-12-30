"""The voter set is closed. The watchdog has no ballot."""
from agents.common import Evaluator
from agents.market import (dev_watcher, liquidity_warden, migration, tg_scanner,
                           volume_analyst, whale_tracker, x_sentiment)
from agents.risk import macro_chief, rug_guard
from agents.trade import exit_manager, position_sizer, sniper_exec

VOTERS: dict[str, Evaluator] = {
    "WHALE_TRACKER": whale_tracker,
    "DEV_WATCHER": dev_watcher,
    "RUG_GUARD": rug_guard,
    "X_SENTIMENT": x_sentiment,
    "VOLUME_ANALYST": volume_analyst,
    "LIQUIDITY_WARDEN": liquidity_warden,
    "TG_SCANNER": tg_scanner,
    "MIGRATION": migration,
    "POSITION_SIZER": position_sizer,
    "SNIPER_EXEC": sniper_exec,
    "EXIT_MANAGER": exit_manager,
    "MACRO_CHIEF": macro_chief,
}
