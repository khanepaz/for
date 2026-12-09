
import MetaTrader5 as mt5
import pandas as pd


# ==========================================
# SETTINGS
# ==========================================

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

BARS = 1000
ADX_MIN = 20

TIMEFRAME_H1 = mt5.TIMEFRAME_H1
TIMEFRAME_H4 = mt5.TIMEFRAME_H4


# ==========================================
# MARKET DATA
# ==========================================

def get_market_data(symbol, timeframe):

    rates = mt5.copy_rates_from_pos(
        symbol,
        timeframe,
        1,
        BARS
    )

    if rates is None or len(rates) < 250:
        raise RuntimeError(
            "Insufficient data: {}".format(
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
    for period in [20, 50, 200]:

        df["EMA{}".format(period)] = (
            df["close"].ewm(
                span=period,
                adjust=False
            ).mean()
        )

    # RSI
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

    tr = pd.concat(
        [
            df["high"] - df["low"],
            (df["high"] - previous_close).abs(),
            (df["low"] - previous_close).abs()
        ],
        axis=1
    ).max(axis=1)

    # ATR
    df["ATR"] = tr.ewm(
        alpha=1 / 14,
        adjust=False,
        min_periods=14
    ).mean()

    # Directional Movement
    up_move = df["high"].diff()
    down_move = -df["low"].diff()

    plus_dm = pd.Series(0.0, index=df.index)
    minus_dm = pd.Series(0.0, index=df.index)

    plus_condition = (
        (up_move > down_move) &
        (up_move > 0)
    )

    minus_condition = (
        (down_move > up_move) &
        (down_move > 0)
    )

    plus_dm.loc[plus_condition] = (
        up_move.loc[plus_condition]
    )

    minus_dm.loc[minus_condition] = (
        down_move.loc[minus_condition]
    )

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

    safe_atr = df["ATR"].replace(0, float("nan"))

    df["PLUS_DI"] = 100 * smooth_plus / safe_atr
    df["MINUS_DI"] = 100 * smooth_minus / safe_atr

    di_sum = (
        df["PLUS_DI"] + df["MINUS_DI"]
    ).replace(0, float("nan"))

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
# ANALYZE ONE SYMBOL
# ==========================================

def analyze_symbol(symbol):

    info = mt5.symbol_info(symbol)

    if info is None:
        raise RuntimeError("Symbol not found")

    if not mt5.symbol_select(symbol, True):
        raise RuntimeError("Cannot select symbol")

    if info.trade_mode != mt5.SYMBOL_TRADE_MODE_FULL:
        raise RuntimeError("Symbol is not fully tradable")

    h1 = calculate_indicators(
        get_market_data(symbol, TIMEFRAME_H1)
    )

    h4 = calculate_indicators(
        get_market_data(symbol, TIMEFRAME_H4)
    )

    h1_last = h1.iloc[-1]
    h4_last = h4.iloc[-1]

    # Check indicator validity
    required_values = [
        h1_last["RSI"],
        h1_last["ADX"],
        h1_last["MACD_HIST"],
        h1_last["PLUS_DI"],
        h1_last["MINUS_DI"],
        h4_last["EMA200"]
    ]

    if pd.isna(required_values).any():
        raise RuntimeError("Indicator calculation incomplete")

    h1_trend = detect_h1_trend(h1_last)
    h4_trend = detect_h4_trend(h4_last)

    # Confirmation conditions
    adx_ok = h1_last["ADX"] >= ADX_MIN

    buy_momentum = [
        h1_last["MACD_HIST"] > 0,
        50 <= h1_last["RSI"] <= 68,
        h1_last["PLUS_DI"] > h1_last["MINUS_DI"]
    ]

    sell_momentum = [
        h1_last["MACD_HIST"] < 0,
        32 <= h1_last["RSI"] <= 50,
        h1_last["MINUS_DI"] > h1_last["PLUS_DI"]
    ]

    buy_score = sum(buy_momentum)
    sell_score = sum(sell_momentum)

    signal = "HOLD"
    reason = "Conditions not complete"

    if not adx_ok:

        reason = "Weak trend: ADX below threshold"

    elif (
        h4_trend == "BULLISH" and
        h1_trend == "BULLISH" and
        buy_score >= 2
    ):

        signal = "BUY"
        reason = "Bullish trend and momentum confirmed"

    elif (
        h4_trend == "BEARISH" and
        h1_trend == "BEARISH" and
        sell_score >= 2
    ):

        signal = "SELL"
        reason = "Bearish trend and momentum confirmed"

    # Current spread
    tick = mt5.symbol_info_tick(symbol)

    if tick is None:
        raise RuntimeError("Tick data unavailable")

    spread_price = tick.ask - tick.bid

    spread_points = (
        spread_price / info.point
        if info.point > 0 else 0
    )

    return {
        "symbol": symbol,
        "signal": signal,
        "reason": reason,
        "h1_trend": h1_trend,
        "h4_trend": h4_trend,
        "close": h1_last["close"],
        "rsi": h1_last["RSI"],
        "adx": h1_last["ADX"],
        "macd_hist": h1_last["MACD_HIST"],
        "plus_di": h1_last["PLUS_DI"],
        "minus_di": h1_last["MINUS_DI"],
        "atr": h1_last["ATR"],
        "buy_score": buy_score,
        "sell_score": sell_score,
        "spread_price": spread_price,
        "spread_points": spread_points,
        "time": h1_last["time"]
    }


# ==========================================
# SCAN ALL SYMBOLS
# ==========================================

def scan_market():

    results = []

    print("\n" + "=" * 100)
    print("MULTI MARKET ANALYSIS")
    print("=" * 100)

    for symbol in WATCHLIST:

        print("\nAnalyzing:", symbol)

        try:

            result = analyze_symbol(symbol)
            results.append(result)

            print("Signal:", result["signal"])
            print("H4:", result["h4_trend"])
            print("H1:", result["h1_trend"])
            print("RSI:", round(result["rsi"], 2))
            print("ADX:", round(result["adx"], 2))
            print("BUY SCORE:", result["buy_score"], "/ 3")
            print("SELL SCORE:", result["sell_score"], "/ 3")
            print("Spread:", round(result["spread_price"], 5))
            print("Reason:", result["reason"])

        except Exception as error:

            print("ERROR:", str(error))

    # Summary table
    print("\n\n" + "=" * 110)
    print("FINAL MARKET SUMMARY")
    print("=" * 110)

    if not results:
        print("No successful analysis.")
        return

    summary = pd.DataFrame(results)

    columns = [
        "symbol",
        "signal",
        "h4_trend",
        "h1_trend",
        "rsi",
        "adx",
        "buy_score",
        "sell_score",
        "spread_price"
    ]

    print(
        summary[columns].round(5).to_string(
            index=False
        )
    )

    print("\n" + "=" * 110)
    print("ANALYSIS COMPLETED - NO ORDERS SENT")
    print("=" * 110)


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

        account = mt5.account_info()

        if account is None:
            raise RuntimeError("Account unavailable")

        print("Connected:", account.server)
        print("Balance:", account.balance)

        scan_market()

    except Exception as error:

        print("\nFATAL ERROR:", error)

    finally:

        mt5.shutdown()
