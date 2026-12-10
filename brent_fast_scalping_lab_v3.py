
# -*- coding: utf-8 -*-

"""
BRENT FAST SCALPING LAB v3
BACKTEST ONLY - NO ORDERS

Strategy:
M1 Entry
M5 Trend Filter
EMA 9 / EMA 21
RSI 14
ATR 14
SL = 1 ATR
TP = RR * ATR

Risk Cycle:
First 5 trades:
    3 losses or more -> STOP
    3 wins or more   -> continue to trade 8

After trade 8:
    REVIEW_REQUIRED

Breakeven is classified as LOSS.
All decisions use NET profit.

NO LIVE ORDERS.
"""

import os
import math
import traceback
from datetime import timedelta

import numpy as np
import pandas as pd
import MetaTrader5 as mt5


# ============================================================
# CONFIGURATION
# ============================================================

SYMBOL = "BRN_i"

MT5_PATH = r"C:\Program Files\Alpari MT5\terminal64.exe"

START_BALANCE = 100.0

VOLUME = 0.01

M1_BARS = 20000
M5_BARS = 10000

TRAIN_RATIO = 0.70

EMA_FAST = 9
EMA_SLOW = 21
EMA_M5 = 20

RSI_PERIOD = 14
ATR_PERIOD = 14

RSI_BUY = 52
RSI_SELL = 48

SL_ATR = 1.0

RR_VALUES = [1.0, 1.5, 2.0]

MAX_HOLDING_BARS = 5

COMMISSION_PER_LOT = 0.0

SLIPPAGE_POINTS = 0.0

USE_CURRENT_SPREAD_FALLBACK = True

# Net profit <= 0 is a loss.
NET_PROFIT_TOLERANCE = 0.0

OUTPUT_DIR = os.path.dirname(os.path.abspath(__file__))


# ============================================================
# INDICATORS
# ============================================================

def calculate_ema(series, period):

    return series.ewm(
        span=period,
        adjust=False,
        min_periods=period
    ).mean()


def calculate_rsi(series, period=14):

    delta = series.diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1.0 / period,
        adjust=False,
        min_periods=period
    ).mean()

    avg_loss = loss.ewm(
        alpha=1.0 / period,
        adjust=False,
        min_periods=period
    ).mean()

    rs = avg_gain / avg_loss.replace(0, np.nan)

    rsi = 100.0 - (100.0 / (1.0 + rs))

    rsi = rsi.where(avg_loss != 0, 100.0)

    return rsi


def calculate_atr(df, period=14):

    previous_close = df["close"].shift(1)

    tr1 = df["high"] - df["low"]

    tr2 = (df["high"] - previous_close).abs()

    tr3 = (df["low"] - previous_close).abs()

    true_range = pd.concat(
        [tr1, tr2, tr3],
        axis=1
    ).max(axis=1)

    return true_range.ewm(
        alpha=1.0 / period,
        adjust=False,
        min_periods=period
    ).mean()


# ============================================================
# MT5 DATA
# ============================================================


def initialize_mt5():

    terminal_path = MT5_PATH

    if not os.path.isfile(terminal_path):

        raise FileNotFoundError(
            "MT5 terminal executable not found: " +
            terminal_path
        )

    initialized = mt5.initialize(
        path=terminal_path,
        timeout=60000
    )

    if not initialized:

        error = mt5.last_error()

        raise RuntimeError(
            "MT5 initialization failed: " +
            str(error)
        )

    account = mt5.account_info()

    if account is None:

        raise RuntimeError(
            "Cannot read MT5 account information."
        )

    symbol_info = mt5.symbol_info(SYMBOL)

    if symbol_info is None:

        raise RuntimeError(
            "Symbol not found: " + SYMBOL
        )

    if not symbol_info.visible:

        if not mt5.symbol_select(SYMBOL, True):

            raise RuntimeError(
                "Cannot select symbol."
            )

    return account, symbol_info


def load_rates(timeframe, count):

    rates = mt5.copy_rates_from_pos(
        SYMBOL,
        timeframe,
        0,
        count
    )

    if rates is None or len(rates) == 0:

        raise RuntimeError(
            "No rates received. MT5 error: " +
            str(mt5.last_error())
        )

    df = pd.DataFrame(rates)

    df["time"] = pd.to_datetime(
        df["time"],
        unit="s",
        utc=True
    )

    df = df.sort_values("time").reset_index(drop=True)

    # Remove currently forming candle.
    if len(df) > 1:
        df = df.iloc[:-1].copy()

    return df.reset_index(drop=True)


# ============================================================
# DATASET AND SIGNALS
# ============================================================

def build_dataset(m1, m5, point, current_spread_points):

    m1 = m1.copy()
    m5 = m5.copy()

    # M1 indicators
    m1["ema_fast"] = calculate_ema(
        m1["close"],
        EMA_FAST
    )

    m1["ema_slow"] = calculate_ema(
        m1["close"],
        EMA_SLOW
    )

    m1["rsi"] = calculate_rsi(
        m1["close"],
        RSI_PERIOD
    )

    m1["atr"] = calculate_atr(
        m1,
        ATR_PERIOD
    )

    # M5 trend
    m5["ema_m5"] = calculate_ema(
        m5["close"],
        EMA_M5
    )

    m5["m5_close_time"] = (
        m5["time"] + pd.Timedelta(minutes=5)
    )

    m1["m1_close_time"] = (
        m1["time"] + pd.Timedelta(minutes=1)
    )

    # Only use M5 candles already closed
    m1 = pd.merge_asof(
        m1.sort_values("m1_close_time"),
        m5[
            [
                "m5_close_time",
                "close",
                "ema_m5"
            ]
        ].sort_values("m5_close_time"),
        left_on="m1_close_time",
        right_on="m5_close_time",
        direction="backward"
    )

    m1 = m1.rename(
        columns={
            "close_x": "close",
            "close_y": "m5_close"
        }
    )

    # Raw signals based on completed M1 candle
    buy_condition = (
        (m1["ema_fast"] > m1["ema_slow"]) &
        (m1["rsi"] >= RSI_BUY) &
        (m1["m5_close"] > m1["ema_m5"])
    )

    sell_condition = (
        (m1["ema_fast"] < m1["ema_slow"]) &
        (m1["rsi"] <= RSI_SELL) &
        (m1["m5_close"] < m1["ema_m5"])
    )

    m1["raw_signal"] = 0

    m1.loc[buy_condition, "raw_signal"] = 1

    m1.loc[sell_condition, "raw_signal"] = -1

    # Signal and ATR become available at next M1 candle open.
    m1["signal"] = m1["raw_signal"].shift(1)

    m1["entry_atr"] = m1["atr"].shift(1)

    # Historical spread in points
    m1["spread_points"] = pd.to_numeric(
        m1["spread"],
        errors="coerce"
    )

    valid_spread = m1.loc[
        m1["spread_points"] > 0,
        "spread_points"
    ]

    if len(valid_spread) > 0:

        spread_fallback = float(
            valid_spread.median()
        )

        spread_source = "Historical M1 median"

    else:

        if not USE_CURRENT_SPREAD_FALLBACK:

            raise RuntimeError(
                "No valid historical spread."
            )

        spread_fallback = float(
            current_spread_points
        )

        spread_source = "Current spread fallback"

    m1["spread_points"] = m1[
        "spread_points"
    ].fillna(0)

    m1.loc[
        m1["spread_points"] <= 0,
        "spread_points"
    ] = spread_fallback

    m1["spread_price"] = (
        m1["spread_points"] * point
    )

    m1 = m1.replace(
        [np.inf, -np.inf],
        np.nan
    )

    m1 = m1.dropna(
        subset=[
            "signal",
            "entry_atr",
            "m5_close",
            "ema_m5"
        ]
    ).reset_index(drop=True)

    m1["signal"] = m1["signal"].astype(int)

    return m1, spread_fallback, spread_source


# ============================================================
# PNL
# ============================================================

def calculate_pnl(
    side,
    entry_price,
    exit_price,
    volume,
    contract_size,
    commission_per_lot,
    slippage_price
):

    if side == "BUY":

        adjusted_exit = exit_price - slippage_price

        gross = (
            adjusted_exit - entry_price
        ) * contract_size * volume

    else:

        adjusted_exit = exit_price + slippage_price

        gross = (
            entry_price - adjusted_exit
        ) * contract_size * volume

    commission = (
        2.0 * volume * commission_per_lot
    )

    net = gross - commission

    return {
        "gross_profit": gross,
        "commission": commission,
        "net_profit": net,
        "adjusted_exit": adjusted_exit
    }


# ============================================================
# EXECUTION MODEL
# ============================================================

def evaluate_bar_exit(
    side,
    bar,
    sl,
    tp,
    spread_price
):

    bid_open = float(bar["open"])
    bid_high = float(bar["high"])
    bid_low = float(bar["low"])

    ask_open = bid_open + spread_price
    ask_high = bid_high + spread_price
    ask_low = bid_low + spread_price

    if side == "BUY":

        # Gap stop
        if bid_open <= sl:

            return bid_open, "GAP_SL"

        # Gap target
        if bid_open >= tp:

            return bid_open, "GAP_TP"

        stop_hit = bid_low <= sl

        target_hit = bid_high >= tp

        # Conservative rule:
        # SL first if both are touched.
        if stop_hit:

            return sl, "SL"

        if target_hit:

            return tp, "TP"

    else:

        # Gap stop
        if ask_open >= sl:

            return ask_open, "GAP_SL"

        # Gap target
        if ask_open <= tp:

            return ask_open, "GAP_TP"

        stop_hit = ask_high >= sl

        target_hit = ask_low <= tp

        if stop_hit:

            return sl, "SL"

        if target_hit:

            return tp, "TP"

    return None, None


# ============================================================
# SYNTHETIC TESTS
# ============================================================

def run_synthetic_tests():

    tests = []

    # BUY normal SL
    price, reason = evaluate_bar_exit(
        "BUY",
        {
            "open": 100.0,
            "high": 100.2,
            "low": 99.4,
            "close": 99.8
        },
        99.5,
        101.0,
        0.1
    )

    tests.append(reason == "SL")

    # BUY gap SL
    price, reason = evaluate_bar_exit(
        "BUY",
        {
            "open": 99.3,
            "high": 99.8,
            "low": 99.0,
            "close": 99.4
        },
        99.5,
        101.0,
        0.1
    )

    tests.append(reason == "GAP_SL")

    # BUY TP
    price, reason = evaluate_bar_exit(
        "BUY",
        {
            "open": 100.0,
            "high": 101.2,
            "low": 99.8,
            "close": 101.0
        },
        99.0,
        101.0,
        0.1
    )

    tests.append(reason == "TP")

    # SELL normal SL
    price, reason = evaluate_bar_exit(
        "SELL",
        {
            "open": 100.0,
            "high": 100.6,
            "low": 99.8,
            "close": 100.4
        },
        100.5,
        98.0,
        0.1
    )

    tests.append(reason == "SL")

    # SELL gap SL
    price, reason = evaluate_bar_exit(
        "SELL",
        {
            "open": 100.6,
            "high": 100.8,
            "low": 100.3,
            "close": 100.5
        },
        100.5,
        98.0,
        0.1
    )

    tests.append(reason == "GAP_SL")

    # SELL TP
    price, reason = evaluate_bar_exit(
        "SELL",
        {
            "open": 100.0,
            "high": 100.2,
            "low": 97.8,
            "close": 98.0
        },
        101.0,
        98.0,
        0.1
    )

    tests.append(reason == "TP")

    # Same bar SL and TP -> SL first
    price, reason = evaluate_bar_exit(
        "BUY",
        {
            "open": 100.0,
            "high": 102.0,
            "low": 98.0,
            "close": 101.0
        },
        99.0,
        101.0,
        0.1
    )

    tests.append(reason == "SL")

    passed = sum(tests)

    print(
        "Synthetic execution tests:",
        passed,
        "/",
        len(tests),
        "PASSED"
    )

    if passed != len(tests):

        raise RuntimeError(
            "Synthetic execution test failed."
        )


# ============================================================
# TRADE CYCLE CONTROLLER
# ============================================================

class TradeCycleController:

    def __init__(self):

        self.reset()

    def reset(self):

        self.trades = 0

        self.wins = 0

        self.losses = 0

        self.status = "ACTIVE"

    def register_trade(self, net_profit):

        if self.status not in (
            "ACTIVE",
            "CONTINUE_TO_8"
        ):

            return self.status

        self.trades += 1

        # Strict rule:
        # Positive NET = win
        # Zero or negative NET = loss
        if float(net_profit) > NET_PROFIT_TOLERANCE:

            self.wins += 1

        else:

            self.losses += 1

        # First checkpoint
        if self.trades == 5:

            if self.losses >= 3:

                self.status = "STOP_LOSSES"

            elif self.wins >= 3:

                self.status = "CONTINUE_TO_8"

        # Second checkpoint
        elif self.trades == 8:

            self.status = "REVIEW_REQUIRED"

        return self.status

    def can_open_trade(self):

        return self.status in (
            "ACTIVE",
            "CONTINUE_TO_8"
        )

    def get_report(self):

        return {
            "cycle_trades": self.trades,
            "cycle_wins": self.wins,
            "cycle_losses": self.losses,
            "cycle_status": self.status
        }


# ============================================================
# DRAWDOWN
# ============================================================

def update_drawdown(balance, peak_balance):

    peak_balance = max(
        peak_balance,
        balance
    )

    drawdown = peak_balance - balance

    return peak_balance, drawdown


# ============================================================
# BACKTEST ENGINE
# ============================================================

def run_backtest(
    df,
    mode,
    split_name,
    rr,
    contract_size,
    point
):

    balance = START_BALANCE

    peak_balance = START_BALANCE

    max_drawdown = 0.0

    position = None

    trades = []

    equity_rows = []

    controller = TradeCycleController()

    slippage_price = (
        SLIPPAGE_POINTS * point
    )

    for i in range(len(df)):

        bar = df.iloc[i]

        current_time = bar["time"]

        closed_this_bar = False

        # ----------------------------------------------------
        # PROCESS OPEN POSITION
        # ----------------------------------------------------

        if position is not None:

            if i > position["entry_index"]:

                held_bars = (
                    i - position["entry_index"]
                )

                exit_price, exit_reason = evaluate_bar_exit(
                    position["side"],
                    bar,
                    position["sl"],
                    position["tp"],
                    float(bar["spread_price"])
                )

                # Maximum holding period
                if exit_reason is None:

                    if held_bars >= MAX_HOLDING_BARS:

                        if position["side"] == "BUY":

                            exit_price = float(
                                bar["close"]
                            )

                        else:

                            exit_price = (
                                float(bar["close"]) +
                                float(bar["spread_price"])
                            )

                        exit_reason = "TIME_EXIT"

                if exit_reason is not None:

                    pnl = calculate_pnl(
                        position["side"],
                        position["entry_price"],
                        exit_price,
                        VOLUME,
                        contract_size,
                        COMMISSION_PER_LOT,
                        slippage_price
                    )

                    net_profit = pnl["net_profit"]

                    balance += net_profit

                    peak_balance, current_dd = update_drawdown(
                        balance,
                        peak_balance
                    )

                    max_drawdown = max(
                        max_drawdown,
                        current_dd
                    )

                    cycle_status = controller.register_trade(
                        net_profit
                    )

                    report = controller.get_report()

                    trades.append({

                        "mode": mode,
                        "split": split_name,
                        "rr": rr,

                        "side": position["side"],

                        "entry_time": position["entry_time"],
                        "exit_time": current_time,

                        "entry_price": position["entry_price"],

                        "exit_price": pnl["adjusted_exit"],

                        "sl": position["sl"],
                        "tp": position["tp"],

                        "held_bars": held_bars,

                        "exit_reason": exit_reason,

                        "initial_risk_usd": position["initial_risk_usd"],

                        "gross_profit": pnl["gross_profit"],

                        "commission": pnl["commission"],

                        "net_profit": net_profit,

                        "balance_after_trade": balance,

                        "cycle_trade_number": report["cycle_trades"],

                        "cycle_wins": report["cycle_wins"],

                        "cycle_losses": report["cycle_losses"],

                        "cycle_status": cycle_status

                    })

                    position = None

                    closed_this_bar = True

        # ----------------------------------------------------
        # OPEN NEW POSITION
        # ----------------------------------------------------

        if (
            position is None
            and not closed_this_bar
            and controller.can_open_trade()
            and balance > 0
            and i < len(df) - 1
        ):

            signal = int(bar["signal"])

            atr = float(bar["entry_atr"])

            if signal != 0 and np.isfinite(atr) and atr > 0:

                if mode == "REVERSE":

                    signal *= -1

                spread_price = float(
                    bar["spread_price"]
                )

                bid_open = float(
                    bar["open"]
                )

                if signal == 1:

                    side = "BUY"

                    entry_price = (
                        bid_open +
                        spread_price +
                        slippage_price
                    )

                else:

                    side = "SELL"

                    entry_price = (
                        bid_open -
                        slippage_price
                    )

                risk_distance = (
                    SL_ATR * atr
                )

                if risk_distance <= spread_price:

                    # Avoid stops unrealistically close
                    # to the spread.
                    pass

                else:

                    if side == "BUY":

                        sl = entry_price - risk_distance

                        tp = (
                            entry_price +
                            risk_distance * rr
                        )

                    else:

                        sl = entry_price + risk_distance

                        tp = (
                            entry_price -
                            risk_distance * rr
                        )

                    initial_risk_usd = (
                        risk_distance *
                        contract_size *
                        VOLUME
                    )

                    position = {

                        "side": side,

                        "entry_index": i,

                        "entry_time": current_time,

                        "entry_price": entry_price,

                        "sl": sl,

                        "tp": tp,

                        "initial_risk_usd": initial_risk_usd

                    }

        # ----------------------------------------------------
        # EQUITY RECORD
        # ----------------------------------------------------

        peak_balance, current_dd = update_drawdown(
            balance,
            peak_balance
        )

        max_drawdown = max(
            max_drawdown,
            current_dd
        )

        equity_rows.append({

            "mode": mode,

            "split": split_name,

            "rr": rr,

            "time": current_time,

            "balance": balance,

            "peak_balance": peak_balance,

            "max_drawdown_to_date": max_drawdown,

            "cycle_trades": controller.trades,

            "cycle_wins": controller.wins,

            "cycle_losses": controller.losses,

            "cycle_status": controller.status

        })

        # Stop if account is exhausted
        if balance <= 0 and position is None:

            break

    # --------------------------------------------------------
    # FORCE CLOSE AT END OF DATA
    # --------------------------------------------------------

    if position is not None:

        last_bar = df.iloc[-1]

        if position["side"] == "BUY":

            exit_price = float(
                last_bar["close"]
            )

        else:

            exit_price = (
                float(last_bar["close"]) +
                float(last_bar["spread_price"])
            )

        pnl = calculate_pnl(
            position["side"],
            position["entry_price"],
            exit_price,
            VOLUME,
            contract_size,
            COMMISSION_PER_LOT,
            slippage_price
        )

        balance += pnl["net_profit"]

        peak_balance, current_dd = update_drawdown(
            balance,
            peak_balance
        )

        max_drawdown = max(
            max_drawdown,
            current_dd
        )

        cycle_status = controller.register_trade(
            pnl["net_profit"]
        )

        report = controller.get_report()

        trades.append({

            "mode": mode,
            "split": split_name,
            "rr": rr,

            "side": position["side"],

            "entry_time": position["entry_time"],
            "exit_time": last_bar["time"],

            "entry_price": position["entry_price"],

            "exit_price": pnl["adjusted_exit"],

            "sl": position["sl"],
            "tp": position["tp"],

            "held_bars": (
                len(df) - 1 - position["entry_index"]
            ),

            "exit_reason": "END_OF_SPLIT",

            "initial_risk_usd": position["initial_risk_usd"],

            "gross_profit": pnl["gross_profit"],

            "commission": pnl["commission"],

            "net_profit": pnl["net_profit"],

            "balance_after_trade": balance,

            "cycle_trade_number": report["cycle_trades"],

            "cycle_wins": report["cycle_wins"],

            "cycle_losses": report["cycle_losses"],

            "cycle_status": cycle_status

        })

    # Final equity record
    final_report = controller.get_report()

    equity_rows.append({

        "mode": mode,

        "split": split_name,

        "rr": rr,

        "time": df.iloc[-1]["time"],

        "balance": balance,

        "peak_balance": peak_balance,

        "max_drawdown_to_date": max_drawdown,

        "cycle_trades": final_report["cycle_trades"],

        "cycle_wins": final_report["cycle_wins"],

        "cycle_losses": final_report["cycle_losses"],

        "cycle_status": final_report["cycle_status"]

    })

    return trades, equity_rows, final_report


# ============================================================
# SUMMARY
# ============================================================

def profit_factor(profits):

    profits = np.asarray(
        profits,
        dtype=float
    )

    gross_profit = profits[
        profits > 0
    ].sum()

    gross_loss = abs(
        profits[profits < 0].sum()
    )

    if gross_loss == 0:

        if gross_profit > 0:
            return float("inf")

        return 0.0

    return float(
        gross_profit / gross_loss
    )


def make_summary(trades_df, equity_df):

    if trades_df.empty:

        return pd.DataFrame()

    rows = []

    for keys, group in trades_df.groupby(
        ["mode", "split", "rr"]
    ):

        mode, split_name, rr = keys

        profits = pd.to_numeric(
            group["net_profit"],
            errors="coerce"
        )

        if profits.isna().any():

            raise ValueError(
                "Invalid net profit values in summary."
            )

        wins = int(
            (profits > NET_PROFIT_TOLERANCE).sum()
        )

        # Zero profit is a loss
        losses = int(
            (profits <= NET_PROFIT_TOLERANCE).sum()
        )

        total = len(profits)

        if wins + losses != total:

            raise AssertionError(
                "Trade counts do not reconcile."
            )

        eq = equity_df[
            (equity_df["mode"] == mode) &
            (equity_df["split"] == split_name) &
            (equity_df["rr"] == rr)
        ]

        max_dd = (
            float(eq["max_drawdown_to_date"].max())
            if not eq.empty else 0.0
        )

        last_status = (
            str(group.iloc[-1]["cycle_status"])
        )

        net = float(
            profits.sum()
        )

        rows.append({

            "mode": mode,

            "split": split_name,

            "rr": rr,

            "trades": total,

            "wins": wins,

            "losses": losses,

            "breakeven_classified_as_loss": int(
                (profits == 0).sum()
            ),

            "count_check": wins + losses,

            "win_rate_pct": (
                wins / total * 100.0
                if total else 0.0
            ),

            "net_profit_usd": net,

            "ending_balance_usd": (
                START_BALANCE + net
            ),

            "profit_factor": profit_factor(
                profits.tolist()
            ),

            "expectancy_usd": (
                net / total
                if total else 0.0
            ),

            "max_equity_drawdown_usd": max_dd,

            "avg_initial_risk_usd": float(
                group["initial_risk_usd"].mean()
            ),

            "max_initial_risk_usd": float(
                group["initial_risk_usd"].max()
            ),

            "gap_sl_count": int(
                (group["exit_reason"] == "GAP_SL").sum()
            ),

            "gap_tp_count": int(
                (group["exit_reason"] == "GAP_TP").sum()
            ),

            "time_exit_count": int(
                (group["exit_reason"] == "TIME_EXIT").sum()
            ),

            "end_of_split_count": int(
                (group["exit_reason"] == "END_OF_SPLIT").sum()
            ),

            "cycle_status": last_status,

            "cycle_wins": int(
                group.iloc[-1]["cycle_wins"]
            ),

            "cycle_losses": int(
                group.iloc[-1]["cycle_losses"]
            )

        })

    result = pd.DataFrame(rows)

    result = result.sort_values(
        ["split", "rr", "mode"]
    ).reset_index(drop=True)

    if not (
        result["trades"] ==
        result["wins"] +
        result["losses"]
    ).all():

        raise AssertionError(
            "Summary trade counts do not reconcile."
        )

    return result


# ============================================================
# MAIN
# ============================================================

def main():

    print("=" * 72)

    print("BRENT FAST SCALPING LAB v3")

    print("BACKTEST ONLY - NO ORDERS")

    print("=" * 72)

    run_synthetic_tests()

    account, symbol_info = initialize_mt5()

    print("Terminal: Alpari MT5")

    print("Server:", account.server)

    print("Reference account balance:", account.balance)

    print("Simulated balance:", START_BALANCE)

    print("Symbol:", SYMBOL)

    print("Contract size:", symbol_info.trade_contract_size)

    print("Point:", symbol_info.point)

    print("Current spread:", symbol_info.ask - symbol_info.bid)

    print("Volume:", VOLUME)

    print("\nLoading M1...")

    m1 = load_rates(
        mt5.TIMEFRAME_M1,
        M1_BARS
    )

    print("M1 bars:", len(m1))

    print("\nLoading M5...")

    m5 = load_rates(
        mt5.TIMEFRAME_M5,
        M5_BARS
    )

    print("M5 bars:", len(m5))

    current_spread_points = (
        (symbol_info.ask - symbol_info.bid) /
        symbol_info.point
    )

    dataset, spread_fallback, spread_source = build_dataset(
        m1,
        m5,
        symbol_info.point,
        current_spread_points
    )

    print("\nSpread source:", spread_source)

    print("Spread fallback points:", spread_fallback)

    print("Usable bars:", len(dataset))

    split_index = int(
        len(dataset) * TRAIN_RATIO
    )

    train_df = dataset.iloc[
        :split_index
    ].copy().reset_index(drop=True)

    test_df = dataset.iloc[
        split_index:
    ].copy().reset_index(drop=True)

    print("Train bars:", len(train_df))

    print("Test bars:", len(test_df))

    print(
        "Signal counts:",
        dataset["signal"].value_counts().to_dict()
    )

    print("SL ATR:", SL_ATR)

    print("RR values:", RR_VALUES)

    print("Maximum holding bars:", MAX_HOLDING_BARS)

    print("Commission per lot:", COMMISSION_PER_LOT)

    print("Slippage points:", SLIPPAGE_POINTS)

    print("\nCycle control:")

    print("First checkpoint: 5 trades")

    print("3 losses -> STOP")

    print("3 wins -> continue to trade 8")

    print("After trade 8 -> REVIEW REQUIRED")

    print("Breakeven -> LOSS")

    all_trades = []

    all_equity = []

    for split_name, split_df in [
        ("TRAIN", train_df),
        ("TEST", test_df)
    ]:

        for mode in [
            "NORMAL",
            "REVERSE"
        ]:

            for rr in RR_VALUES:

                print(
                    "\nRunning:",
                    split_name,
                    mode,
                    "RR:",
                    rr
                )

                trades, equity, report = run_backtest(
                    split_df,
                    mode,
                    split_name,
                    rr,
                    symbol_info.trade_contract_size,
                    symbol_info.point
                )

                all_trades.extend(trades)

                all_equity.extend(equity)

                print(
                    "Cycle report:",
                    report
                )

    trades_df = pd.DataFrame(
        all_trades
    )

    equity_df = pd.DataFrame(
        all_equity
    )

    summary_df = make_summary(
        trades_df,
        equity_df
    )

    signals_df = dataset[
        [
            "time",
            "open",
            "high",
            "low",
            "close",
            "spread_points",
            "spread_price",
            "ema_fast",
            "ema_slow",
            "rsi",
            "atr",
            "m5_close",
            "ema_m5",
            "raw_signal",
            "signal",
            "entry_atr"
        ]
    ].copy()

    # --------------------------------------------------------
    # SAVE FILES
    # --------------------------------------------------------

    summary_path = os.path.join(
        OUTPUT_DIR,
        "brent_scalping_summary_v3.csv"
    )

    trades_path = os.path.join(
        OUTPUT_DIR,
        "brent_scalping_trades_v3.csv"
    )

    equity_path = os.path.join(
        OUTPUT_DIR,
        "brent_scalping_equity_v3.csv"
    )

    signals_path = os.path.join(
        OUTPUT_DIR,
        "brent_scalping_signals_v3.csv"
    )

    summary_df.to_csv(
        summary_path,
        index=False
    )

    trades_df.to_csv(
        trades_path,
        index=False
    )

    equity_df.to_csv(
        equity_path,
        index=False
    )

    signals_df.to_csv(
        signals_path,
        index=False
    )

    # --------------------------------------------------------
    # PRINT SUMMARY
    # --------------------------------------------------------

    print("\n" + "=" * 72)

    print("SUMMARY")

    print("=" * 72)

    if summary_df.empty:

        print("No trades generated.")

    else:

        print(
            summary_df.to_string(index=False)
        )

    print("\nFiles saved:")

    print(summary_path)

    print(trades_path)

    print(equity_path)

    print(signals_path)

    print("\nLIMITATIONS:")

    print(
        "1. Backtest only. No live orders."
    )

    print(
        "2. OHLC cannot reveal exact intrabar price sequence."
    )

    print(
        "3. Same-bar SL/TP is resolved as SL first."
    )

    print(
        "4. Spread is assumed constant within each M1 candle."
    )

    print(
        "5. Zero historical spreads are replaced by the median."
    )

    print(
        "6. Commission and slippage are configurable."
    )

    print(
        "7. Margin, swap, stop-out and latency are not simulated."
    )

    print(
        "8. Gap execution can produce a negative simulated balance."
    )

    print(
        "9. After trade 8, the system stops for manual review."
    )

    print(
        "10. This is a strategy hypothesis, not a trained AI model."
    )

    print("\nNo orders were sent.")


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":

    try:

        main()

    except Exception as exc:

        print("\nERROR:", str(exc))

        traceback.print_exc()

    finally:

        mt5.shutdown()
