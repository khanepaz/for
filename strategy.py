
import MetaTrader5 as mt5
import pandas as pd


# ==========================================
# SETTINGS
# ==========================================

SYMBOL = "EURUSD_i"
BARS = 500

ADX_MIN = 20

TIMEFRAME_H1 = mt5.TIMEFRAME_H1
TIMEFRAME_H4 = mt5.TIMEFRAME_H4


# ==========================================
# MARKET DATA
# ==========================================

def get_market_data(symbol, timeframe, bars):

    rates = mt5.copy_rates_from_pos(
        symbol,
        timeframe,
        1,       # Only closed candles
        bars
    )

    if rates is None or len(rates) < 250:
        raise RuntimeError(
            "Not enough market data: {}".format(
                mt5.last_error()
            )
        )

    df = pd.DataFrame(rates)

    df["time"] = pd.to_datetime(
        df["time"],
        unit="s",
        utc=True
    )

    return df


# ==========================================
# INDICATORS
# ==========================================

def calculate_indicators(df):

    df = df.copy()

    # EMA
    df["EMA20"] = df["close"].ewm(
        span=20,
        adjust=False
    ).mean()

    df["EMA50"] = df["close"].ewm(
        span=50,
        adjust=False
    ).mean()

    df["EMA200"] = df["close"].ewm(
        span=200,
        adjust=False
    ).mean()

    # RSI - Wilder method
    delta = df["close"].diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    rs = avg_gain / avg_loss

    df["RSI"] = 100 - (100 / (1 + rs))

    # MACD
    ema12 = df["close"].ewm(
        span=12,
        adjust=False
    ).mean()

    ema26 = df["close"].ewm(
        span=26,
        adjust=False
    ).mean()

    df["MACD"] = ema12 - ema26

    df["MACD_SIGNAL"] = df["MACD"].ewm(
        span=9,
        adjust=False
    ).mean()

    df["MACD_HIST"] = (
        df["MACD"] - df["MACD_SIGNAL"]
    )

    # True Range
    previous_close = df["close"].shift(1)

    tr1 = df["high"] - df["low"]
    tr2 = (df["high"] - previous_close).abs()
    tr3 = (df["low"] - previous_close).abs()

    df["TR"] = pd.concat(
        [tr1, tr2, tr3],
        axis=1
    ).max(axis=1)

    # ATR
    df["ATR"] = df["TR"].ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    # Directional Movement
    up_move = df["high"].diff()
    down_move = -df["low"].diff()

    plus_dm = pd.Series(
        0.0,
        index=df.index
    )

    minus_dm = pd.Series(
        0.0,
        index=df.index
    )

    plus_condition = (
        (up_move > down_move) &
        (up_move > 0)
    )

    minus_condition = (
        (down_move > up_move) &
        (down_move > 0)
    )

    plus_dm.loc[plus_condition] = up_move.loc[
        plus_condition
    ]

    minus_dm.loc[minus_condition] = down_move.loc[
        minus_condition
    ]

    smooth_plus = plus_dm.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    smooth_minus = minus_dm.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    df["PLUS_DI"] = (
        100 * smooth_plus / df["ATR"]
    )

    df["MINUS_DI"] = (
        100 * smooth_minus / df["ATR"]
    )

    di_sum = df["PLUS_DI"] + df["MINUS_DI"]

    dx = (
        100 *
        (df["PLUS_DI"] - df["MINUS_DI"]).abs() /
        di_sum
    )

    df["ADX"] = dx.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    return df


# ==========================================
# TREND DETECTION
# ==========================================

def detect_h4_trend(row):

    if (
        row["close"] > row["EMA50"] and
        row["EMA50"] > row["EMA200"]
    ):
        return "BULLISH"

    if (
        row["close"] < row["EMA50"] and
        row["EMA50"] < row["EMA200"]
    ):
        return "BEARISH"

    return "MIXED"


def detect_h1_trend(row):

    if (
        row["close"] > row["EMA20"] and
        row["EMA20"] > row["EMA50"]
    ):
        return "BULLISH"

    if (
        row["close"] < row["EMA20"] and
        row["EMA20"] < row["EMA50"]
    ):
        return "BEARISH"

    return "MIXED"


# ==========================================
# STRATEGY ENGINE
# ==========================================

def analyze_market():

    h1 = calculate_indicators(
        get_market_data(
            SYMBOL,
            TIMEFRAME_H1,
            BARS
        )
    )

    h4 = calculate_indicators(
        get_market_data(
            SYMBOL,
            TIMEFRAME_H4,
            BARS
        )
    )

    h1_last = h1.iloc[-1]
    h4_last = h4.iloc[-1]

    h4_trend = detect_h4_trend(h4_last)
    h1_trend = detect_h1_trend(h1_last)

    # Basic conditions
    adx_ok = h1_last["ADX"] >= ADX_MIN

    buy_conditions = {
        "H4 trend": h4_trend == "BULLISH",
        "H1 trend": h1_trend == "BULLISH",
        "ADX": adx_ok,
        "MACD": h1_last["MACD_HIST"] > 0,
        "RSI": (
            50 <= h1_last["RSI"] <= 68
        ),
        "DI": (
            h1_last["PLUS_DI"] >
            h1_last["MINUS_DI"]
        )
    }

    sell_conditions = {
        "H4 trend": h4_trend == "BEARISH",
        "H1 trend": h1_trend == "BEARISH",
        "ADX": adx_ok,
        "MACD": h1_last["MACD_HIST"] < 0,
        "RSI": (
            32 <= h1_last["RSI"] <= 50
        ),
        "DI": (
            h1_last["MINUS_DI"] >
            h1_last["PLUS_DI"]
        )
    }

    # Count confirmations
    buy_score = sum(buy_conditions.values())
    sell_score = sum(sell_conditions.values())

    # Decision
    signal = "HOLD"
    reasons = []

    if not adx_ok:
        reasons.append(
            "قدرت روند ضعیف است؛ ADX کمتر از 20"
        )

    elif (
        h4_trend == "BULLISH" and
        h1_trend == "BULLISH" and
        sum([
            buy_conditions["MACD"],
            buy_conditions["RSI"],
            buy_conditions["DI"]
        ]) >= 2
    ):
        signal = "BUY"
        reasons.append(
            "روند H4 و H1 صعودی و حداقل دو تأیید مومنتوم برقرار است."
        )

    elif (
        h4_trend == "BEARISH" and
        h1_trend == "BEARISH" and
        sum([
            sell_conditions["MACD"],
            sell_conditions["RSI"],
            sell_conditions["DI"]
        ]) >= 2
    ):
        signal = "SELL"
        reasons.append(
            "روند H4 و H1 نزولی و حداقل دو تأیید مومنتوم برقرار است."
        )

    else:
        reasons.append(
            "شرایط ورود کامل نیست یا دو تایم‌فریم هم‌جهت نیستند."
        )

    # Output
    print("\n" + "=" * 45)
    print("         TRADING STRATEGY")
    print("=" * 45)

    print("Symbol:", SYMBOL)

    print(
        "H1 Candle:",
        h1_last["time"]
    )

    print(
        "H4 Candle:",
        h4_last["time"]
    )

    print("\n--- H4 ANALYSIS ---")

    print("Trend:", h4_trend)
    print("Close:", round(h4_last["close"], 5))
    print("EMA50:", round(h4_last["EMA50"], 5))
    print("EMA200:", round(h4_last["EMA200"], 5))

    print("\n--- H1 ANALYSIS ---")

    print("Trend:", h1_trend)
    print("Close:", round(h1_last["close"], 5))
    print("EMA20:", round(h1_last["EMA20"], 5))
    print("EMA50:", round(h1_last["EMA50"], 5))
    print("RSI:", round(h1_last["RSI"], 2))
    print("MACD Histogram:", round(h1_last["MACD_HIST"], 6))
    print("ADX:", round(h1_last["ADX"], 2))
    print("PLUS DI:", round(h1_last["PLUS_DI"], 2))
    print("MINUS DI:", round(h1_last["MINUS_DI"], 2))
    print("ATR:", round(h1_last["ATR"], 6))

    print("\n--- CONDITIONS ---")

    for name, result in buy_conditions.items():
        print(
            "BUY  {}: {}".format(
                name,
                "PASS" if result else "FAIL"
            )
        )

    for name, result in sell_conditions.items():
        print(
            "SELL {}: {}".format(
                name,
                "PASS" if result else "FAIL"
            )
        )

    print("\n--- FINAL DECISION ---")

    print("SIGNAL:", signal)

    print(
        "BUY SCORE: {}/6".format(buy_score)
    )

    print(
        "SELL SCORE: {}/6".format(sell_score)
    )

    for reason in reasons:
        print("REASON:", reason)

    print("=" * 45)

    return {
        "symbol": SYMBOL,
        "signal": signal,
        "buy_score": buy_score,
        "sell_score": sell_score,
        "h1_trend": h1_trend,
        "h4_trend": h4_trend,
        "reasons": reasons
    }


# ==========================================
# MAIN
# ==========================================

if __name__ == "__main__":

    try:

        if not mt5.initialize():
            raise RuntimeError(
                "MT5 initialization failed: {}".format(
                    mt5.last_error()
                )
            )

        if not mt5.symbol_select(SYMBOL, True):
            raise RuntimeError(
                "Symbol not available: {}".format(SYMBOL)
            )

        result = analyze_market()

    except Exception as error:

        print("\nERROR:", error)

    finally:

        mt5.shutdown()
