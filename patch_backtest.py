
# -*- coding: utf-8 -*-
"""
Create backtest_fixed.py from backtest.py.
The original backtest.py remains unchanged.
"""

import os
import sys


SOURCE_FILE = "backtest.py"
OUTPUT_FILE = "backtest_fixed.py"


def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(
            "{}: expected 1 match, found {}".format(label, count)
        )
    return text.replace(old, new, 1)


def main():

    if not os.path.isfile(SOURCE_FILE):
        raise RuntimeError("backtest.py not found in this folder")

    with open(SOURCE_FILE, "r", encoding="utf-8") as f:
        code = f.read()

    # --------------------------------------------------------
    # 1. IMPORTS AND SETTINGS
    # --------------------------------------------------------

    code = replace_once(
        code,
        "import os\nfrom datetime import timedelta",
        "import os\nimport math\nfrom datetime import timedelta",
        "imports"
    )

    code = replace_once(
        code,
        "VOLUME = 0.01\nSL_ATR_MULTIPLIER = 1.5\nTP_ATR_MULTIPLIER = 2.0",
        "VOLUME = 0.01\n"
        "USE_RISK_BASED_VOLUME = False\n"
        "RISK_PER_TRADE_PCT = 1.0\n"
        "SL_ATR_MULTIPLIER = 1.5\n"
        "TP_ATR_MULTIPLIER = 2.0",
        "risk settings"
    )

    # --------------------------------------------------------
    # 2. SPREAD VALIDATION
    # --------------------------------------------------------

    code = replace_once(
        code,
        '    if "spread" not in df.columns:\n'
        '        df["spread"] = FALLBACK_SPREAD_POINTS\n'
        '\n'
        '    df["spread"] = pd.to_numeric(df["spread"], errors="coerce")\n'
        '    df["spread"] = df["spread"].fillna(FALLBACK_SPREAD_POINTS)\n'
        '    df.loc[df["spread"] <= 0, "spread"] = FALLBACK_SPREAD_POINTS',
        '    if "spread" not in df.columns:\n'
        '        df["spread"] = float("nan")\n'
        '\n'
        '    df["spread"] = pd.to_numeric(df["spread"], errors="coerce")\n'
        '    df["spread_missing_or_zero"] = (\n'
        '        df["spread"].isna() | (df["spread"] <= 0)\n'
        '    )\n'
        '    df["spread"] = df["spread"].fillna(FALLBACK_SPREAD_POINTS)\n'
        '    df.loc[df["spread"] <= 0, "spread"] = FALLBACK_SPREAD_POINTS',
        "spread validation"
    )

    # --------------------------------------------------------
    # 3. VOLUME CALCULATION
    # --------------------------------------------------------

    code = replace_once(
        code,
        "def simulate_symbol(symbol):\n"
        "    if not mt5.symbol_select(symbol, True):",

        'def calculate_trade_volume(symbol, order_type, entry, sl, info):\n'
        '    """Calculate fixed or optional percentage-risk volume."""\n'
        '    if not USE_RISK_BASED_VOLUME:\n'
        '        volume = VOLUME\n'
        '        risk_money = abs(\n'
        '            calculate_profit(symbol, order_type, volume, entry, sl)\n'
        '        )\n'
        '        return volume, risk_money\n'
        '\n'
        '    account = mt5.account_info()\n'
        '    if account is None or account.balance <= 0:\n'
        '        raise RuntimeError("Account balance unavailable")\n'
        '\n'
        '    risk_budget = account.balance * RISK_PER_TRADE_PCT / 100.0\n'
        '    loss_per_lot = abs(\n'
        '        calculate_profit(symbol, order_type, 1.0, entry, sl)\n'
        '    )\n'
        '    if loss_per_lot <= 0:\n'
        '        return 0.0, 0.0\n'
        '\n'
        '    raw_volume = risk_budget / loss_per_lot\n'
        '    step = float(info.volume_step)\n'
        '    min_volume = float(info.volume_min)\n'
        '    max_volume = float(info.volume_max)\n'
        '\n'
        '    if step <= 0:\n'
        '        raise RuntimeError("Invalid volume step")\n'
        '\n'
        '    volume = math.floor(raw_volume / step) * step\n'
        '    volume = round(volume, 8)\n'
        '\n'
        '    if volume < min_volume:\n'
        '        return 0.0, 0.0\n'
        '    if volume > max_volume:\n'
        '        volume = max_volume\n'
        '\n'
        '    risk_money = abs(\n'
        '        calculate_profit(symbol, order_type, volume, entry, sl)\n'
        '    )\n'
        '    return volume, risk_money\n'
        '\n'
        '\n'
        'def simulate_symbol(symbol):\n'
        '    if not mt5.symbol_select(symbol, True):',
        "volume calculation"
    )

    # --------------------------------------------------------
    # 4. PROCESS THE FINAL CANDLE
    # --------------------------------------------------------

    code = replace_once(
        code,
        '    for i in range(len(data) - 1):\n'
        '        row = data.iloc[i]\n'
        '        next_row = data.iloc[i + 1]\n'
        '\n'
        '        if float(row["spread"]) <= 0:\n'
        '            zero_spread_count += 1',

        '    for i in range(len(data)):\n'
        '        row = data.iloc[i]\n'
        '        next_row = data.iloc[i + 1] if i + 1 < len(data) else None\n'
        '\n'
        '        if bool(row.get("spread_missing_or_zero", False)):\n'
        '            zero_spread_count += 1',
        "final candle loop"
    )

    # --------------------------------------------------------
    # 5. USE ACTUAL POSITION VOLUME WHEN CLOSING
    # --------------------------------------------------------

    code = replace_once(
        code,
        '                    VOLUME,\n'
        '                    position["entry"],',
        '                    position["volume"],\n'
        '                    position["entry"],',
        "exit volume"
    )

    code = replace_once(
        code,
        '                commission = (\n'
        '                    COMMISSION_PER_LOT_ROUND_TURN * VOLUME\n'
        '                )',
        '                commission = (\n'
        '                    COMMISSION_PER_LOT_ROUND_TURN * position["volume"]\n'
        '                )',
        "exit commission"
    )

    code = replace_once(
        code,
        '                    "atr_at_entry": position["atr"],\n'
        '                    "exit_reason": exit_reason,',
        '                    "atr_at_entry": position["atr"],\n'
        '                    "volume": position["volume"],\n'
        '                    "exit_reason": exit_reason,',
        "trade volume output"
    )

    # --------------------------------------------------------
    # 6. DO NOT OPEN A NEW POSITION ON THE LAST CANDLE
    # --------------------------------------------------------

    code = replace_once(
        code,
        '        if position is None and row["signal"] in ["BUY", "SELL"]:\n'
        '            entry_spread = float(next_row["spread"]) * info.point',

        '        if (\n'
        '            position is None\n'
        '            and next_row is not None\n'
        '            and row["signal"] in ["BUY", "SELL"]\n'
        '        ):\n'
        '            entry_spread = float(next_row["spread"]) * info.point',
        "last candle entry"
    )

    # --------------------------------------------------------
    # 7. CALCULATE VOLUME AT ENTRY
    # --------------------------------------------------------

    code = replace_once(
        code,
        '            risk_money = abs(calculate_profit(\n'
        '                symbol, order_type, VOLUME, entry, sl\n'
        '            ))\n'
        '\n'
        '            if risk_money <= 0:\n'
        '                continue\n'
        '\n'
        '            position = {\n'
        '                "side": side,\n'
        '                "entry": entry,\n'
        '                "sl": sl,\n'
        '                "tp": tp,\n'
        '                "atr": atr,\n'
        '                "risk_money": risk_money,',

        '            trade_volume, risk_money = calculate_trade_volume(\n'
        '                symbol, order_type, entry, sl, info\n'
        '            )\n'
        '\n'
        '            if trade_volume <= 0 or risk_money <= 0:\n'
        '                continue\n'
        '\n'
        '            position = {\n'
        '                "side": side,\n'
        '                "entry": entry,\n'
        '                "sl": sl,\n'
        '                "tp": tp,\n'
        '                "atr": atr,\n'
        '                "volume": trade_volume,\n'
        '                "risk_money": risk_money,',
        "entry volume"
    )

    # --------------------------------------------------------
    # 8. END OF DATA CLOSE
    # --------------------------------------------------------

    code = replace_once(
        code,
        '            symbol, order_type, VOLUME, position["entry"], exit_price\n'
        '        )\n'
        '        commission = COMMISSION_PER_LOT_ROUND_TURN * VOLUME',

        '            symbol, order_type, position["volume"],\n'
        '            position["entry"], exit_price\n'
        '        )\n'
        '        commission = (\n'
        '            COMMISSION_PER_LOT_ROUND_TURN * position["volume"]\n'
        '        )',
        "end of data volume"
    )

    code = replace_once(
        code,
        '            "atr_at_entry": position["atr"],\n'
        '            "exit_reason": "END_OF_DATA",',

        '            "atr_at_entry": position["atr"],\n'
        '            "volume": position["volume"],\n'
        '            "exit_reason": "END_OF_DATA",',
        "end of data output"
    )

    # --------------------------------------------------------
    # 9. DRAWDOWN FIX
    # --------------------------------------------------------

    code = replace_once(
        code,
        '    equity = df["net_profit"].cumsum()\n'
        '    peak = equity.cummax()\n'
        '    drawdown = peak - equity',

        '    equity = pd.concat(\n'
        '        [\n'
        '            pd.Series([0.0]),\n'
        '            df["net_profit"].cumsum().reset_index(drop=True)\n'
        '        ],\n'
        '        ignore_index=True\n'
        '    )\n'
        '    peak = equity.cummax()\n'
        '    drawdown = peak - equity',
        "drawdown baseline"
    )

    # --------------------------------------------------------
    # 10. DISPLAY SETTINGS
    # --------------------------------------------------------

    code = replace_once(
        code,
        '    print("Volume:", VOLUME)\n'
        '    print("Stop Loss: {} x ATR".format(SL_ATR_MULTIPLIER))',

        '    print("Fixed volume:", VOLUME)\n'
        '    print("Risk-based volume enabled:", USE_RISK_BASED_VOLUME)\n'
        '    if USE_RISK_BASED_VOLUME:\n'
        '        print("Risk per trade (%):", RISK_PER_TRADE_PCT)\n'
        '    print("Stop Loss: {} x ATR".format(SL_ATR_MULTIPLIER))',
        "settings display"
    )

    # --------------------------------------------------------
    # 11. VALIDATE AND SAVE
    # --------------------------------------------------------

    required = [
        "for i in range(len(data)):",
        'pd.Series([0.0])',
        "spread_missing_or_zero",
        '"volume": position["volume"]',
        "USE_RISK_BASED_VOLUME = False"
    ]

    for item in required:
        if item not in code:
            raise RuntimeError("Validation failed: {}".format(item))

    with open(OUTPUT_FILE, "w", encoding="utf-8", newline="\n") as f:
        f.write(code)

    print("=" * 60)
    print("BACKTEST FILE CREATED")
    print("=" * 60)
    print("File:", os.path.abspath(OUTPUT_FILE))
    print("Original file preserved:", SOURCE_FILE)
    print("")
    print("Corrections applied:")
    print("1. Final candle is processed.")
    print("2. Drawdown includes initial equity.")
    print("3. Missing spreads are counted correctly.")
    print("4. Actual volume is recorded per trade.")
    print("5. Optional risk sizing added, but disabled.")
    print("")
    print("NO TRADING ORDERS ARE SENT.")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("PATCH FAILED:", str(error))
        sys.exit(1)
