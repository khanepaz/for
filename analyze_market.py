
import MetaTrader5 as mt5
import pandas as pd

SYMBOL = "EURUSD_i"
TIMEFRAME = mt5.TIMEFRAME_H1
CANDLE_COUNT = 250


def calculate_indicators(df):

    # Moving averages
    df["EMA20"] = df["close"].ewm(
        span=20, adjust=False
    ).mean()

    df["EMA50"] = df["close"].ewm(
        span=50, adjust=False
    ).mean()

    df["EMA200"] = df["close"].ewm(
        span=200, adjust=False
    ).mean()

    # RSI 14 - Wilder smoothing
    delta = df["close"].diff()

    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)

    avg_gain = gain.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    avg_loss = loss.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    rs = avg_gain / avg_loss.replace(0, float("nan"))

    df["RSI"] = 100 - (100 / (1 + rs))

    # MACD
    ema12 = df["close"].ewm(
        span=12, adjust=False
    ).mean()

    ema26 = df["close"].ewm(
        span=26, adjust=False
    ).mean()

    df["MACD"] = ema12 - ema26

    df["MACD_SIGNAL"] = df["MACD"].ewm(
        span=9, adjust=False
    ).mean()

    df["MACD_HIST"] = (
        df["MACD"] - df["MACD_SIGNAL"]
    )

    # ATR and ADX
    high = df["high"]
    low = df["low"]
    close = df["close"]

    previous_close = close.shift(1)

    tr = pd.concat([
        high - low,
        (high - previous_close).abs(),
        (low - previous_close).abs()
    ], axis=1).max(axis=1)

    df["ATR"] = tr.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    up_move = high.diff()
    down_move = -low.diff()

    plus_dm = up_move.where(
        (up_move > down_move) & (up_move > 0), 0.0
    )

    minus_dm = down_move.where(
        (down_move > up_move) & (down_move > 0), 0.0
    )

    plus_di = 100 * plus_dm.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean() / df["ATR"]

    minus_di = 100 * minus_dm.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean() / df["ATR"]

    dx = (
        100 * (plus_di - minus_di).abs() /
        (plus_di + minus_di).replace(0, float("nan"))
    )

    df["ADX"] = dx.ewm(
        alpha=1/14, adjust=False, min_periods=14
    ).mean()

    df["PLUS_DI"] = plus_di
    df["MINUS_DI"] = minus_di

    return df


def main():

    if not mt5.initialize():
        print("MT5 ERROR:", mt5.last_error())
        return

    try:
        if not mt5.symbol_select(SYMBOL, True):
            print("Symbol selection failed:", SYMBOL)
            return

        # Start from position 1:
        # Exclude the currently forming candle.
        rates = mt5.copy_rates_from_pos(
            SYMBOL,
            TIMEFRAME,
            1,
            CANDLE_COUNT
        )

        if rates is None or len(rates) < 200:
            print("Insufficient market data")
            print(mt5.last_error())
            return

        df = pd.DataFrame(rates)

        df["time"] = pd.to_datetime(
            df["time"], unit="s"
        )

        df = calculate_indicators(df)

        latest = df.iloc[-1]

        print("\n========== MARKET ANALYSIS ==========")

        print("Symbol:", SYMBOL)
        print("Timeframe: H1")
        print("Candle:", latest["time"])
        print("Close:", latest["close"])

        print("\n========== INDICATORS ==========")

        indicators = [
            "EMA20",
            "EMA50",
            "EMA200",
            "RSI",
            "MACD",
            "MACD_SIGNAL",
            "MACD_HIST",
            "ADX",
            "PLUS_DI",
            "MINUS_DI",
            "ATR"
        ]

        for name in indicators:
            print(
                name + ":",
                round(float(latest[name]), 6)
            )

        print("\n========== TREND ==========")

        if (
            latest["EMA20"] > latest["EMA50"]
            and latest["EMA50"] > latest["EMA200"]
        ):
            print("Trend: BULLISH")

        elif (
            latest["EMA20"] < latest["EMA50"]
            and latest["EMA50"] < latest["EMA200"]
        ):
            print("Trend: BEARISH")

        else:
            print("Trend: MIXED")

        print("\n========== MOMENTUM ==========")

        if latest["RSI"] > 70:
            print("RSI: OVERBOUGHT")

        elif latest["RSI"] < 30:
            print("RSI: OVERSOLD")

        else:
            print("RSI: NEUTRAL")

        if latest["MACD"] > latest["MACD_SIGNAL"]:
            print("MACD: BULLISH")

        else:
            print("MACD: BEARISH")

        if latest["ADX"] >= 25:
            print("ADX: STRONGER TREND")
        else:
            print("ADX: WEAK TREND")

        print("\nAnalysis completed.")

    finally:
        mt5.shutdown()


if __name__ == "__main__":
    main()
