# -*- coding: utf-8 -*-
"""
Historical backtest for the multi-market MT5 strategy.

IMPORTANT:
- Backtest only. This script never sends, modifies, or closes live orders.
- Signals reproduce the current multi_market_analysis.py rules.
- Experimental exit rules: SL = 1.5 * ATR, TP = 2.0 * ATR.
- H4 data is aligned by candle CLOSE time to avoid look-ahead bias.
"""

import MetaTrader5 as mt5
import pandas as pd
import os
import math
from datetime import timedelta


# ============================================================
# SETTINGS
# ============================================================

WATCHLIST = [
    "EURUSD_i",
    "GBPUSD_i",
    "USDJPY_i",
    "XAUUSD_i",
    "XAGUSD_i",
    "BRN_i",
    "WTI_i",
    "NAS100_i",
    "US30_i"
]

# Historical sample size. Increase after the first successful run.
H1_BARS = 5000
H4_BARS = 2500
MIN_BARS = 500

ADX_MIN = 20.0
RSI_PERIOD = 14
ATR_PERIOD = 14
ADX_PERIOD = 14

# Experimental risk/exit assumptions; not part of the original signal rules.
VOLUME = 0.01
USE_RISK_BASED_VOLUME = False
RISK_PER_TRADE_PCT = 1.0
SL_ATR_MULTIPLIER = 1.5
TP_ATR_MULTIPLIER = 2.0

# Set this to the broker's round-turn commission in account currency per 1 lot.
# Keep 0.0 only if commission is genuinely zero or not yet known.
COMMISSION_PER_LOT_ROUND_TURN = 0.0

# If historical candle spread is missing/zero, this fallback is used.
# Zero is NOT a realistic spread assumption. Review the warning in the output.
FALLBACK_SPREAD_POINTS = 0.0

OUTPUT_DIR = "backtest_results"


# ============================================================
# DATA
# ============================================================

def get_rates(symbol, timeframe, bars):
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 1, bars)

    if rates is None:
        raise RuntimeError(
            "Could not retrieve rates: {}".format(mt5.last_error())
        )

    if len(rates) < MIN_BARS:
        raise RuntimeError(
            "Insufficient candles: received {}, minimum {}".format(
                len(rates), MIN_BARS
            )
        )

    df = pd.DataFrame(rates)
    if df.empty:
        raise RuntimeError("No candle data returned")

    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.sort_values("time").drop_duplicates("time").reset_index(drop=True)

    required = ["time", "open", "high", "low", "close"]
    for column in required:
        if column not in df.columns:
            raise RuntimeError("Missing column: {}".format(column))

    if df[["open", "high", "low", "close"]].isnull().any().any():
        raise RuntimeError("OHLC data contains missing values")

    if "spread" not in df.columns:
        df["spread"] = float("nan")

    df["spread"] = pd.to_numeric(df["spread"], errors="coerce")
    df["spread_missing_or_zero"] = (
        df["spread"].isna() | (df["spread"] <= 0)
    )
    df["spread"] = df["spread"].fillna(FALLBACK_SPREAD_POINTS)
    df.loc[df["spread"] <= 0, "spread"] = FALLBACK_SPREAD_POINTS

    return df


# ============================================================
# INDICATORS - SAME FORMULAS AS CURRENT ANALYSIS SCRIPT
# ============================================================

def calculate_indicators(df):
    df = df.copy()

    for period in [20, 50, 200]:
        df["EMA{}".format(period)] = df["close"].ewm(
            span=period, adjust=False
        ).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)

    avg_gain = gain.ewm(
        alpha=1.0 / RSI_PERIOD,
        adjust=False,
        min_periods=RSI_PERIOD
    ).mean()

    avg_loss = loss.ewm(
        alpha=1.0 / RSI_PERIOD,
        adjust=False,
        min_periods=RSI_PERIOD
    ).mean()

    rs = avg_gain / avg_loss.replace(0.0, float("nan"))
    rsi = 100.0 - (100.0 / (1.0 + rs))
    rsi = rsi.mask((avg_loss == 0.0) & (avg_gain > 0.0), 100.0)
    rsi = rsi.mask((avg_gain == 0.0) & (avg_loss > 0.0), 0.0)
    df["RSI"] = rsi

    ema12 = df["close"].ewm(span=12, adjust=False).mean()
    ema26 = df["close"].ewm(span=26, adjust=False).mean()
    df["MACD"] = ema12 - ema26
    df["MACD_SIGNAL"] = df["MACD"].ewm(
        span=9, adjust=False
    ).mean()
    df["MACD_HIST"] = df["MACD"] - df["MACD_SIGNAL"]

    previous_close = df["close"].shift(1)
    true_range = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - previous_close).abs(),
            (df["low"] - previous_close).abs()
        ],
        axis=1
    ).max(axis=1)

    df["ATR"] = true_range.ewm(
        alpha=1.0 / ATR_PERIOD,
        adjust=False,
        min_periods=ATR_PERIOD
    ).mean()

    up_move = df["high"].diff()
    down_move = -df["low"].diff()

    plus_dm = pd.Series(0.0, index=df.index)
    minus_dm = pd.Series(0.0, index=df.index)

    plus_condition = (up_move > down_move) & (up_move > 0.0)
    minus_condition = (down_move > up_move) & (down_move > 0.0)

    plus_dm.loc[plus_condition] = up_move.loc[plus_condition]
    minus_dm.loc[minus_condition] = down_move.loc[minus_condition]

    smooth_plus_dm = plus_dm.ewm(
        alpha=1.0 / ADX_PERIOD,
        adjust=False,
        min_periods=ADX_PERIOD
    ).mean()

    smooth_minus_dm = minus_dm.ewm(
        alpha=1.0 / ADX_PERIOD,
        adjust=False,
        min_periods=ADX_PERIOD
    ).mean()

    safe_atr = df["ATR"].replace(0.0, float("nan"))
    df["PLUS_DI"] = 100.0 * smooth_plus_dm / safe_atr
    df["MINUS_DI"] = 100.0 * smooth_minus_dm / safe_atr

    di_sum = (df["PLUS_DI"] + df["MINUS_DI"]).replace(
        0.0, float("nan")
    )
    dx = 100.0 * (df["PLUS_DI"] - df["MINUS_DI"]).abs() / di_sum

    df["ADX"] = dx.ewm(
        alpha=1.0 / ADX_PERIOD,
        adjust=False,
        min_periods=ADX_PERIOD
    ).mean()

    return df


# ============================================================
# TREND AND SIGNAL RULES - SAME AS CURRENT ANALYSIS SCRIPT
# ============================================================

def detect_h4_trend(row):
    if row["close"] > row["EMA50"] and row["EMA50"] > row["EMA200"]:
        return "BULLISH"
    if row["close"] < row["EMA50"] and row["EMA50"] < row["EMA200"]:
        return "BEARISH"
    return "MIXED"


def detect_h1_trend(row):
    if row["close"] > row["EMA20"] and row["EMA20"] > row["EMA50"]:
        return "BULLISH"
    if row["close"] < row["EMA20"] and row["EMA20"] < row["EMA50"]:
        return "BEARISH"
    return "MIXED"


def add_h4_context(h1, h4):
    """
    H1 decision time is H1 open time + 1 hour.
    H4 becomes usable only at H4 open time + 4 hours.
    merge_asof(backward) selects the latest H4 candle already closed
    at the H1 decision time.
    """
    h1 = h1.copy()
    h4 = h4.copy()

    h1["decision_time"] = h1["time"] + pd.Timedelta(hours=1)
    h4["h4_close_time"] = h4["time"] + pd.Timedelta(hours=4)

    h4 = h4[
        ["h4_close_time", "close", "EMA50", "EMA200"]
    ].copy()

    h4 = h4.rename(
        columns={
            "close": "h4_close",
            "EMA50": "h4_EMA50",
            "EMA200": "h4_EMA200"
        }
    )

    merged = pd.merge_asof(
        h1.sort_values("decision_time"),
        h4.sort_values("h4_close_time"),
        left_on="decision_time",
        right_on="h4_close_time",
        direction="backward"
    )

    return merged


def build_signals(h1, h4):
    h1 = calculate_indicators(h1)
    h4 = calculate_indicators(h4)

    merged = add_h4_context(h1, h4)

    rows = []
    for _, row in merged.iterrows():
        needed = [
            "EMA20", "EMA50", "EMA200", "RSI", "ADX",
            "MACD_HIST", "PLUS_DI", "MINUS_DI", "ATR",
            "h4_close", "h4_EMA50", "h4_EMA200"
        ]

        if any(pd.isna(row[name]) for name in needed):
            rows.append("HOLD")
            continue

        h1_trend = detect_h1_trend(row)

        h4_row = {
            "close": row["h4_close"],
            "EMA50": row["h4_EMA50"],
            "EMA200": row["h4_EMA200"]
        }
        h4_trend = detect_h4_trend(h4_row)

        buy_momentum = [
            row["MACD_HIST"] > 0.0,
            50.0 <= row["RSI"] <= 68.0,
            row["PLUS_DI"] > row["MINUS_DI"]
        ]

        sell_momentum = [
            row["MACD_HIST"] < 0.0,
            32.0 <= row["RSI"] <= 50.0,
            row["MINUS_DI"] > row["PLUS_DI"]
        ]

        buy_momentum_score = sum(buy_momentum)
        sell_momentum_score = sum(sell_momentum)

        buy_trend_score = int(h4_trend == "BULLISH") + int(
            h1_trend == "BULLISH"
        )
        sell_trend_score = int(h4_trend == "BEARISH") + int(
            h1_trend == "BEARISH"
        )

        signal = "HOLD"
        if row["ADX"] >= ADX_MIN:
            if buy_trend_score == 2 and buy_momentum_score >= 2:
                signal = "BUY"
            elif sell_trend_score == 2 and sell_momentum_score >= 2:
                signal = "SELL"

        rows.append(signal)

    merged["signal"] = rows
    return merged


# ============================================================
# EXECUTION SIMULATION
# ============================================================

def calculate_profit(symbol, order_type, volume, entry, exit_price):
    value = mt5.order_calc_profit(
        order_type, symbol, volume, entry, exit_price
    )
    if value is None:
        raise RuntimeError(
            "order_calc_profit failed: {}".format(mt5.last_error())
        )
    return float(value)


def calculate_trade_volume(symbol, order_type, entry, sl, info):
    """Calculate fixed or optional percentage-risk volume."""
    if not USE_RISK_BASED_VOLUME:
        volume = VOLUME
        risk_money = abs(
            calculate_profit(symbol, order_type, volume, entry, sl)
        )
        return volume, risk_money

    account = mt5.account_info()
    if account is None or account.balance <= 0:
        raise RuntimeError("Account balance unavailable")

    risk_budget = account.balance * RISK_PER_TRADE_PCT / 100.0
    loss_per_lot = abs(
        calculate_profit(symbol, order_type, 1.0, entry, sl)
    )
    if loss_per_lot <= 0:
        return 0.0, 0.0

    raw_volume = risk_budget / loss_per_lot
    step = float(info.volume_step)
    min_volume = float(info.volume_min)
    max_volume = float(info.volume_max)

    if step <= 0:
        raise RuntimeError("Invalid volume step")

    volume = math.floor(raw_volume / step) * step
    volume = round(volume, 8)

    if volume < min_volume:
        return 0.0, 0.0
    if volume > max_volume:
        volume = max_volume

    risk_money = abs(
        calculate_profit(symbol, order_type, volume, entry, sl)
    )
    return volume, risk_money


def simulate_symbol(symbol):
    if not mt5.symbol_select(symbol, True):
        raise RuntimeError("Cannot select symbol: {}".format(mt5.last_error()))

    info = mt5.symbol_info(symbol)
    if info is None or info.point <= 0:
        raise RuntimeError("Invalid symbol information")

    h1 = get_rates(symbol, mt5.TIMEFRAME_H1, H1_BARS)
    h4 = get_rates(symbol, mt5.TIMEFRAME_H4, H4_BARS)

    data = build_signals(h1, h4)
    data = data.reset_index(drop=True)

    trades = []
    position = None
    zero_spread_count = 0

    for i in range(len(data)):
        row = data.iloc[i]
        next_row = data.iloc[i + 1] if i + 1 < len(data) else None

        if bool(row.get("spread_missing_or_zero", False)):
            zero_spread_count += 1

        # Manage an existing position using this candle's OHLC.
        if position is not None:
            current_spread = float(row["spread"]) * info.point
            if current_spread <= 0:
                current_spread = FALLBACK_SPREAD_POINTS * info.point

            exit_reason = None
            exit_price = None

            if position["side"] == "BUY":
                hit_sl = float(row["low"]) <= position["sl"]
                hit_tp = float(row["high"]) >= position["tp"]

                # Conservative assumption if both levels are touched.
                if hit_sl:
                    exit_reason = "SL"
                    exit_price = position["sl"]
                elif hit_tp:
                    exit_reason = "TP"
                    exit_price = position["tp"]

                order_type = mt5.ORDER_TYPE_BUY

            else:
                ask_high = float(row["high"]) + current_spread
                ask_low = float(row["low"]) + current_spread
                hit_sl = ask_high >= position["sl"]
                hit_tp = ask_low <= position["tp"]

                if hit_sl:
                    exit_reason = "SL"
                    exit_price = position["sl"]
                elif hit_tp:
                    exit_reason = "TP"
                    exit_price = position["tp"]

                order_type = mt5.ORDER_TYPE_SELL

            if exit_reason is not None:
                gross_profit = calculate_profit(
                    symbol,
                    order_type,
                    position["volume"],
                    position["entry"],
                    exit_price
                )

                commission = (
                    COMMISSION_PER_LOT_ROUND_TURN * position["volume"]
                )
                net_profit = gross_profit - commission
                risk_money = position["risk_money"]
                r_multiple = (
                    net_profit / risk_money if risk_money > 0 else 0.0
                )

                trades.append({
                    "symbol": symbol,
                    "side": position["side"],
                    "signal_time_utc": position["signal_time"],
                    "entry_time_utc": position["entry_time"],
                    "exit_time_utc": row["time"],
                    "entry_price": position["entry"],
                    "exit_price": exit_price,
                    "sl": position["sl"],
                    "tp": position["tp"],
                    "atr_at_entry": position["atr"],
                    "volume": position["volume"],
                    "exit_reason": exit_reason,
                    "gross_profit": gross_profit,
                    "commission": commission,
                    "net_profit": net_profit,
                    "risk_money": risk_money,
                    "r_multiple": r_multiple
                })

                position = None

        # No pyramiding: only one open position per symbol.
        if (
            position is None
            and next_row is not None
            and row["signal"] in ["BUY", "SELL"]
        ):
            entry_spread = float(next_row["spread"]) * info.point
            if entry_spread <= 0:
                entry_spread = FALLBACK_SPREAD_POINTS * info.point

            atr = float(row["ATR"])
            if atr <= 0:
                continue

            if row["signal"] == "BUY":
                side = "BUY"
                order_type = mt5.ORDER_TYPE_BUY
                entry = float(next_row["open"]) + entry_spread
                sl = entry - (atr * SL_ATR_MULTIPLIER)
                tp = entry + (atr * TP_ATR_MULTIPLIER)
            else:
                side = "SELL"
                order_type = mt5.ORDER_TYPE_SELL
                entry = float(next_row["open"])
                # SELL exits execute on the ask side. Shift SL/TP by
                # entry spread so both levels are defined in ask prices.
                sl = entry + entry_spread + (atr * SL_ATR_MULTIPLIER)
                tp = entry + entry_spread - (atr * TP_ATR_MULTIPLIER)

            trade_volume, risk_money = calculate_trade_volume(
                symbol, order_type, entry, sl, info
            )

            if trade_volume <= 0 or risk_money <= 0:
                continue

            position = {
                "side": side,
                "entry": entry,
                "sl": sl,
                "tp": tp,
                "atr": atr,
                "volume": trade_volume,
                "risk_money": risk_money,
                "signal_time": row["time"],
                "entry_time": next_row["time"]
            }

    # Close any remaining open position at the final available close.
    if position is not None and len(data) > 0:
        last = data.iloc[-1]
        last_spread = float(last["spread"]) * info.point
        if last_spread <= 0:
            last_spread = FALLBACK_SPREAD_POINTS * info.point

        if position["side"] == "BUY":
            exit_price = float(last["close"])
            order_type = mt5.ORDER_TYPE_BUY
        else:
            exit_price = float(last["close"]) + last_spread
            order_type = mt5.ORDER_TYPE_SELL

        gross_profit = calculate_profit(
            symbol, order_type, position["volume"],
            position["entry"], exit_price
        )
        commission = (
            COMMISSION_PER_LOT_ROUND_TURN * position["volume"]
        )
        net_profit = gross_profit - commission
        risk_money = position["risk_money"]

        trades.append({
            "symbol": symbol,
            "side": position["side"],
            "signal_time_utc": position["signal_time"],
            "entry_time_utc": position["entry_time"],
            "exit_time_utc": last["time"],
            "entry_price": position["entry"],
            "exit_price": exit_price,
            "sl": position["sl"],
            "tp": position["tp"],
            "atr_at_entry": position["atr"],
            "volume": position["volume"],
            "exit_reason": "END_OF_DATA",
            "gross_profit": gross_profit,
            "commission": commission,
            "net_profit": net_profit,
            "risk_money": risk_money,
            "r_multiple": (
                net_profit / risk_money if risk_money > 0 else 0.0
            )
        })

    return trades, zero_spread_count, len(data)


# ============================================================
# REPORTING
# ============================================================

def summarize_trades(trades):
    if not trades:
        return {
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "win_rate_pct": 0.0,
            "net_profit": 0.0,
            "gross_profit": 0.0,
            "gross_loss": 0.0,
            "profit_factor": 0.0,
            "average_r": 0.0,
            "max_drawdown": 0.0
        }

    df = pd.DataFrame(trades)
    wins = df[df["net_profit"] > 0]
    losses = df[df["net_profit"] < 0]

    gross_profit = float(wins["net_profit"].sum())
    gross_loss = abs(float(losses["net_profit"].sum()))

    if gross_loss > 0:
        profit_factor = gross_profit / gross_loss
    elif gross_profit > 0:
        profit_factor = float("inf")
    else:
        profit_factor = 0.0

    equity = pd.concat(
        [
            pd.Series([0.0]),
            df["net_profit"].cumsum().reset_index(drop=True)
        ],
        ignore_index=True
    )
    peak = equity.cummax()
    drawdown = peak - equity
    max_drawdown = float(drawdown.max()) if len(drawdown) else 0.0

    return {
        "trades": int(len(df)),
        "wins": int(len(wins)),
        "losses": int(len(losses)),
        "win_rate_pct": float(len(wins) / len(df) * 100.0),
        "net_profit": float(df["net_profit"].sum()),
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
        "profit_factor": profit_factor,
        "average_r": float(df["r_multiple"].mean()),
        "max_drawdown": max_drawdown
    }


def main():
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)

    all_trades = []
    summaries = []
    errors = []

    print("=" * 100)
    print("MULTI MARKET BACKTEST - NO ORDERS SENT")
    print("=" * 100)
    print("H1 bars requested:", H1_BARS)
    print("H4 bars requested:", H4_BARS)
    print("ADX threshold:", ADX_MIN)
    print("Fixed volume:", VOLUME)
    print("Risk-based volume enabled:", USE_RISK_BASED_VOLUME)
    if USE_RISK_BASED_VOLUME:
        print("Risk per trade (%):", RISK_PER_TRADE_PCT)
    print("Stop Loss: {} x ATR".format(SL_ATR_MULTIPLIER))
    print("Take Profit: {} x ATR".format(TP_ATR_MULTIPLIER))
    print("Commission per lot round turn:", COMMISSION_PER_LOT_ROUND_TURN)
    print("Fallback spread points:", FALLBACK_SPREAD_POINTS)
    print("")

    for symbol in WATCHLIST:
        print("-" * 80)
        print("Backtesting:", symbol)

        try:
            trades, zero_spread_count, candle_count = simulate_symbol(symbol)
            all_trades.extend(trades)

            stats = summarize_trades(trades)
            stats["symbol"] = symbol
            stats["candles"] = candle_count
            stats["zero_spread_candles"] = zero_spread_count
            summaries.append(stats)

            print("Candles:", candle_count)
            print("Trades:", stats["trades"])
            print("Wins / losses:", stats["wins"], "/", stats["losses"])
            print("Win rate: {:.2f}%".format(stats["win_rate_pct"]))
            print("Net profit: {:.2f}".format(stats["net_profit"]))
            print("Profit factor:", round(stats["profit_factor"], 3))
            print("Average R: {:.3f}".format(stats["average_r"]))
            print("Max drawdown (trade equity): {:.2f}".format(
                stats["max_drawdown"]
            ))

            if zero_spread_count:
                print(
                    "WARNING: {} candles used fallback spread. "
                    "Check broker history spread quality.".format(
                        zero_spread_count
                    )
                )

        except Exception as error:
            errors.append({"symbol": symbol, "error": str(error)})
            print("ERROR:", str(error))

    print("\n" + "=" * 100)
    print("FINAL BACKTEST SUMMARY")
    print("=" * 100)

    if summaries:
        summary_df = pd.DataFrame(summaries)
        columns = [
            "symbol", "candles", "trades", "wins", "losses",
            "win_rate_pct", "net_profit", "profit_factor",
            "average_r", "max_drawdown", "zero_spread_candles"
        ]
        print(summary_df[columns].round(3).to_string(index=False))
        summary_path = os.path.join(OUTPUT_DIR, "summary.csv")
        summary_df[columns].to_csv(summary_path, index=False)
        print("\nSummary saved:", summary_path)

    if all_trades:
        trades_df = pd.DataFrame(all_trades)
        trades_path = os.path.join(OUTPUT_DIR, "trades.csv")
        trades_df.to_csv(trades_path, index=False)
        print("Trades saved:", trades_path)
    else:
        print("No completed trades were generated.")

    if errors:
        print("\nSYMBOL ERRORS")
        for item in errors:
            print("{}: {}".format(item["symbol"], item["error"]))

    print("\n" + "=" * 100)
    print("BACKTEST COMPLETED - NO ORDERS SENT")
    print("Successful symbols:", len(summaries), "/", len(WATCHLIST))
    print("Failed symbols:", len(errors), "/", len(WATCHLIST))
    print("=" * 100)


if __name__ == "__main__":
    try:
        if not mt5.initialize():
            raise RuntimeError(
                "MT5 initialization failed: {}".format(mt5.last_error())
            )

        account = mt5.account_info()
        if account is None:
            raise RuntimeError("Account information unavailable")

        print("Connected:", account.server)
        print("Currency:", account.currency)
        print("Backtest uses historical data only.")

        main()

    except Exception as error:
        print("\nFATAL ERROR:", str(error))

    finally:
        mt5.shutdown()
