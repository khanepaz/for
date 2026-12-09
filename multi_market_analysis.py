# -*- coding: utf-8 -*-
"""Multi-symbol market analysis for MetaTrader 5.

This version is analysis-only. It does not send, modify, or close orders.
"""

import MetaTrader5 as mt5
import pandas as pd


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

# 1000 closed candles provide a better warm-up for EMA200.
BARS = 1000
MIN_BARS = 250
ADX_MIN = 20.0
RSI_PERIOD = 14
ATR_PERIOD = 14
ADX_PERIOD = 14

TIMEFRAME_H1 = mt5.TIMEFRAME_H1
TIMEFRAME_H4 = mt5.TIMEFRAME_H4


# ============================================================
# MARKET DATA
# ============================================================

def get_market_data(symbol, timeframe):
    """Return closed candles only; position 0 (forming candle) is skipped."""

    rates = mt5.copy_rates_from_pos(
        symbol,
        timeframe,
        1,
        BARS
    )

    if rates is None:
        raise RuntimeError(
            "Could not get candles. MT5 error: {}".format(mt5.last_error())
        )

    if len(rates) < MIN_BARS:
        raise RuntimeError(
            "Insufficient candles: received {}, minimum required {}".format(
                len(rates), MIN_BARS
            )
        )

    df = pd.DataFrame(rates)

    if df.empty:
        raise RuntimeError("No candle data returned")

    # MT5 candle timestamps are Unix seconds (UTC).
    df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
    df = df.sort_values("time").reset_index(drop=True)

    required_columns = ["time", "open", "high", "low", "close"]
    for column in required_columns:
        if column not in df.columns:
            raise RuntimeError("Missing candle column: {}".format(column))

    if df[required_columns[1:]].isnull().any().any():
        raise RuntimeError("Candle data contains missing OHLC values")

    return df


# ============================================================
# INDICATORS
# ============================================================

def calculate_indicators(df):
    """Calculate indicators using closed-candle data."""

    df = df.copy()

    # EMA
    for period in [20, 50, 200]:
        df["EMA{}".format(period)] = df["close"].ewm(
            span=period,
            adjust=False
        ).mean()

    # RSI (Wilder-style exponential smoothing)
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

    # If losses are zero and gains exist, RSI is 100.
    rsi = rsi.mask((avg_loss == 0.0) & (avg_gain > 0.0), 100.0)
    # If gains are zero and losses exist, RSI is 0.
    rsi = rsi.mask((avg_gain == 0.0) & (avg_loss > 0.0), 0.0)
    # If both are zero, momentum is undefined rather than forcing a value.
    df["RSI"] = rsi

    # MACD (12, 26, 9)
    ema12 = df["close"].ewm(span=12, adjust=False).mean()
    ema26 = df["close"].ewm(span=26, adjust=False).mean()
    df["MACD"] = ema12 - ema26
    df["MACD_SIGNAL"] = df["MACD"].ewm(
        span=9,
        adjust=False
    ).mean()
    df["MACD_HIST"] = df["MACD"] - df["MACD_SIGNAL"]

    # True Range
    previous_close = df["close"].shift(1)
    true_range = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - previous_close).abs(),
            (df["low"] - previous_close).abs()
        ],
        axis=1
    ).max(axis=1)

    # ATR (Wilder-style smoothing)
    df["ATR"] = true_range.ewm(
        alpha=1.0 / ATR_PERIOD,
        adjust=False,
        min_periods=ATR_PERIOD
    ).mean()

    # Directional Movement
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
# TREND DETECTION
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


# ============================================================
# ANALYZE ONE SYMBOL
# ============================================================

def analyze_symbol(symbol):
    # Select first, then retrieve symbol information.
    if not mt5.symbol_select(symbol, True):
        raise RuntimeError(
            "Cannot select symbol: {}".format(mt5.last_error())
        )

    info = mt5.symbol_info(symbol)
    if info is None:
        raise RuntimeError("Symbol information unavailable")

    if info.trade_mode != mt5.SYMBOL_TRADE_MODE_FULL:
        raise RuntimeError("Symbol is not fully tradable")

    if info.point is None or info.point <= 0:
        raise RuntimeError("Invalid symbol point value")

    h1 = calculate_indicators(get_market_data(symbol, TIMEFRAME_H1))
    h4 = calculate_indicators(get_market_data(symbol, TIMEFRAME_H4))

    h1_last = h1.iloc[-1]
    h4_last = h4.iloc[-1]

    required_h1 = [
        "EMA20", "EMA50", "EMA200", "RSI", "ADX", "MACD_HIST",
        "PLUS_DI", "MINUS_DI", "ATR"
    ]
    required_h4 = ["EMA50", "EMA200"]

    for name in required_h1:
        if pd.isna(h1_last[name]):
            raise RuntimeError("H1 indicator is not ready: {}".format(name))

    for name in required_h4:
        if pd.isna(h4_last[name]):
            raise RuntimeError("H4 indicator is not ready: {}".format(name))

    h1_trend = detect_h1_trend(h1_last)
    h4_trend = detect_h4_trend(h4_last)

    # Momentum confirmations are deliberately kept separate from trend.
    buy_momentum = [
        h1_last["MACD_HIST"] > 0.0,
        50.0 <= h1_last["RSI"] <= 68.0,
        h1_last["PLUS_DI"] > h1_last["MINUS_DI"]
    ]

    sell_momentum = [
        h1_last["MACD_HIST"] < 0.0,
        32.0 <= h1_last["RSI"] <= 50.0,
        h1_last["MINUS_DI"] > h1_last["PLUS_DI"]
    ]

    buy_momentum_score = sum(buy_momentum)
    sell_momentum_score = sum(sell_momentum)

    buy_trend_score = int(h4_trend == "BULLISH") + int(h1_trend == "BULLISH")
    sell_trend_score = int(h4_trend == "BEARISH") + int(h1_trend == "BEARISH")

    buy_total_score = buy_trend_score + buy_momentum_score
    sell_total_score = sell_trend_score + sell_momentum_score

    adx_ok = h1_last["ADX"] >= ADX_MIN
    signal = "HOLD"
    reason = "Trend or momentum conditions are incomplete"

    if not adx_ok:
        reason = "ADX below configured threshold ({:.1f})".format(ADX_MIN)
    elif buy_trend_score == 2 and buy_momentum_score >= 2:
        signal = "BUY"
        reason = "H1 and H4 bullish; at least 2 of 3 momentum checks passed"
    elif sell_trend_score == 2 and sell_momentum_score >= 2:
        signal = "SELL"
        reason = "H1 and H4 bearish; at least 2 of 3 momentum checks passed"

    # Spread is measured in price, points and relative to H1 ATR.
    tick = mt5.symbol_info_tick(symbol)
    if tick is None or tick.ask <= 0.0 or tick.bid <= 0.0:
        raise RuntimeError("Valid tick data unavailable")

    spread_price = tick.ask - tick.bid
    spread_points = spread_price / info.point
    atr = float(h1_last["ATR"])
    spread_to_atr_pct = (spread_price / atr * 100.0) if atr > 0.0 else None
    atr_pct_of_price = (atr / float(h1_last["close"]) * 100.0
                        if float(h1_last["close"]) != 0.0 else None)

    return {
        "symbol": symbol,
        "signal": signal,
        "reason": reason,
        "h4_trend": h4_trend,
        "h1_trend": h1_trend,
        "close": float(h1_last["close"]),
        "rsi": float(h1_last["RSI"]),
        "adx": float(h1_last["ADX"]),
        "adx_ok": adx_ok,
        "macd_hist": float(h1_last["MACD_HIST"]),
        "plus_di": float(h1_last["PLUS_DI"]),
        "minus_di": float(h1_last["MINUS_DI"]),
        "atr": atr,
        "atr_pct_of_price": atr_pct_of_price,
        "buy_trend_score": buy_trend_score,
        "sell_trend_score": sell_trend_score,
        "buy_momentum_score": buy_momentum_score,
        "sell_momentum_score": sell_momentum_score,
        "buy_total_score": buy_total_score,
        "sell_total_score": sell_total_score,
        "spread_price": spread_price,
        "spread_points": spread_points,
        "spread_to_atr_pct": spread_to_atr_pct,
        "time_utc": h1_last["time"]
    }


# ============================================================
# REPORTING
# ============================================================

def print_symbol_result(result):
    print("Signal:", result["signal"])
    print("H4 trend:", result["h4_trend"])
    print("H1 trend:", result["h1_trend"])
    print("RSI:", round(result["rsi"], 2))
    print("ADX:", round(result["adx"], 2),
          "(threshold: {:.1f})".format(ADX_MIN))
    print("BUY trend score:", result["buy_trend_score"], "/ 2")
    print("BUY momentum confirmations:", result["buy_momentum_score"], "/ 3")
    print("BUY combined score:", result["buy_total_score"], "/ 5")
    print("SELL trend score:", result["sell_trend_score"], "/ 2")
    print("SELL momentum confirmations:", result["sell_momentum_score"], "/ 3")
    print("SELL combined score:", result["sell_total_score"], "/ 5")
    print("Spread (price):", round(result["spread_price"], 8))
    print("Spread (points):", round(result["spread_points"], 2))

    if result["spread_to_atr_pct"] is not None:
        print("Spread / H1 ATR:",
              round(result["spread_to_atr_pct"], 2), "%")

    print("Reason:", result["reason"])
    print("Last closed H1 candle (UTC):", result["time_utc"])


def scan_market():
    results = []
    errors = []

    print("\n" + "=" * 110)
    print("MULTI MARKET ANALYSIS - ANALYSIS ONLY")
    print("=" * 110)
    print("Watchlist:", len(WATCHLIST), "symbols")
    print("Requested candles per timeframe:", BARS)
    print("ADX threshold:", ADX_MIN)
    print("No orders will be sent by this program.")

    for symbol in WATCHLIST:
        print("\n" + "-" * 80)
        print("Analyzing:", symbol)

        try:
            result = analyze_symbol(symbol)
            results.append(result)
            print_symbol_result(result)
        except Exception as error:
            errors.append({"symbol": symbol, "error": str(error)})
            print("ERROR:", str(error))

    print("\n\n" + "=" * 125)
    print("FINAL MARKET SUMMARY")
    print("=" * 125)

    if results:
        summary = pd.DataFrame(results)
        columns = [
            "symbol", "signal", "h4_trend", "h1_trend", "rsi", "adx",
            "buy_trend_score", "buy_momentum_score", "buy_total_score",
            "sell_trend_score", "sell_momentum_score", "sell_total_score",
            "spread_points", "spread_to_atr_pct"
        ]
        print(summary[columns].round(3).to_string(index=False))
    else:
        print("No symbol was analyzed successfully.")

    if errors:
        print("\nSYMBOL ERRORS")
        for item in errors:
            print("{}: {}".format(item["symbol"], item["error"]))

    print("\n" + "=" * 125)
    print("ANALYSIS COMPLETED - NO ORDERS SENT")
    print("Successful symbols:", len(results), "/", len(WATCHLIST))
    print("Failed symbols:", len(errors), "/", len(WATCHLIST))
    print("=" * 125)

    return results, errors


# ============================================================
# MAIN
# ============================================================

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
        print("Balance:", account.balance)
        print("Currency:", account.currency)

        scan_market()

    except Exception as error:
        print("\nFATAL ERROR:", str(error))

    finally:
        mt5.shutdown()
