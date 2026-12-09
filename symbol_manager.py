
import MetaTrader5 as mt5


# ==========================================
# SYMBOL CONFIGURATION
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

TIMEFRAMES = {
    "H1": mt5.TIMEFRAME_H1,
    "H4": mt5.TIMEFRAME_H4
}

BARS = 250


# ==========================================
# TRADE MODE
# ==========================================

def get_trade_mode(mode):

    modes = {
        mt5.SYMBOL_TRADE_MODE_DISABLED: "DISABLED",
        mt5.SYMBOL_TRADE_MODE_LONGONLY: "LONG ONLY",
        mt5.SYMBOL_TRADE_MODE_SHORTONLY: "SHORT ONLY",
        mt5.SYMBOL_TRADE_MODE_CLOSEONLY: "CLOSE ONLY",
        mt5.SYMBOL_TRADE_MODE_FULL: "FULL"
    }

    return modes.get(mode, "UNKNOWN")


# ==========================================
# SYMBOL VALIDATION
# ==========================================

def inspect_symbol(symbol_name):

    print("\n" + "=" * 55)
    print("SYMBOL:", symbol_name)
    print("=" * 55)

    info = mt5.symbol_info(symbol_name)

    if info is None:
        print("STATUS: SYMBOL NOT FOUND")
        return

    print("Description:", info.description)
    print("Trade Mode:", get_trade_mode(info.trade_mode))
    print("Visible:", info.visible)

    if info.trade_mode != mt5.SYMBOL_TRADE_MODE_FULL:
        print("STATUS: NOT AVAILABLE FOR FULL TRADING")
        return

    # Select symbol in Market Watch
    if not info.visible:

        selected = mt5.symbol_select(
            symbol_name,
            True
        )

        if not selected:
            print("STATUS: CANNOT SELECT SYMBOL")
            print("ERROR:", mt5.last_error())
            return

    # Refresh symbol information
    info = mt5.symbol_info(symbol_name)

    tick = mt5.symbol_info_tick(symbol_name)

    if tick is None:
        print("STATUS: NO TICK DATA")
        return

    print("\n--- MARKET DATA ---")

    print("Bid:", tick.bid)
    print("Ask:", tick.ask)

    if tick.bid > 0:
        print(
            "Spread:",
            round(tick.ask - tick.bid, info.digits)
        )

    print("\n--- CONTRACT SPECIFICATIONS ---")

    print("Digits:", info.digits)
    print("Point:", info.point)
    print("Contract Size:", info.trade_contract_size)
    print("Tick Size:", info.trade_tick_size)
    print("Tick Value:", info.trade_tick_value)

    print("Min Volume:", info.volume_min)
    print("Max Volume:", info.volume_max)
    print("Volume Step:", info.volume_step)

    print("Stops Level:", info.trade_stops_level)
    print("Freeze Level:", info.trade_freeze_level)

    print("\n--- TIMEFRAME DATA ---")

    for tf_name, tf_value in TIMEFRAMES.items():

        rates = mt5.copy_rates_from_pos(
            symbol_name,
            tf_value,
            1,
            BARS
        )

        if rates is None:
            print(
                tf_name,
                ": ERROR",
                mt5.last_error()
            )
            continue

        print(
            tf_name,
            ":",
            len(rates),
            "candles received"
        )

    print("\nSTATUS: INSPECTION COMPLETED")


# ==========================================
# MAIN
# ==========================================

def main():

    if not mt5.initialize():

        print(
            "MT5 INITIALIZATION FAILED:",
            mt5.last_error()
        )

        return

    try:

        account = mt5.account_info()

        if account is None:
            print("Cannot read account.")
            return

        print("=" * 55)
        print("MULTI SYMBOL MANAGER")
        print("=" * 55)

        print("Server:", account.server)
        print("Currency:", account.currency)
        print("Balance:", account.balance)

        for symbol in WATCHLIST:

            inspect_symbol(symbol)

        print("\n" + "=" * 55)
        print("ALL SYMBOLS INSPECTED")
        print("=" * 55)

    finally:

        mt5.shutdown()


if __name__ == "__main__":

    main()
