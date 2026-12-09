
import MetaTrader5 as mt5


# ==========================================
# SETTINGS
# ==========================================

SEARCH_TERMS = [
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "XAU",
    "GOLD",
    "XAG",
    "SILVER",
    "BRENT",
    "UKOIL",
    "USOIL",
    "WTI",
    "OIL",
    "NAS",
    "US30",
    "SPX",
    "DAX",
    "BTC"
]


# ==========================================
# SYMBOL SCANNER
# ==========================================

def scan_symbols():

    symbols = mt5.symbols_get()

    if symbols is None:
        print("Cannot retrieve symbols.")
        print("MT5 error:", mt5.last_error())
        return

    print("\nTotal broker symbols:", len(symbols))

    matches = []

    for symbol in symbols:

        name = symbol.name.upper()
        description = (symbol.description or "").upper()
        path = (symbol.path or "").upper()

        search_text = (
            name + " " + description + " " + path
        )

        matched_terms = []

        for term in SEARCH_TERMS:

            if term in search_text:
                matched_terms.append(term)

        if matched_terms:
            matches.append(symbol)

    if not matches:
        print("\nNo matching symbols found.")
        return

    print("\n" + "=" * 90)
    print("              AVAILABLE TRADING SYMBOLS")
    print("=" * 90)

    for symbol in matches:

        info = {
            "Name": symbol.name,
            "Description": symbol.description,
            "Visible": symbol.visible,
            "Trade Mode": symbol.trade_mode,
            "Digits": symbol.digits,
            "Point": symbol.point,
            "Contract Size": symbol.trade_contract_size,
            "Tick Size": symbol.trade_tick_size,
            "Tick Value": symbol.trade_tick_value,
            "Min Volume": symbol.volume_min,
            "Max Volume": symbol.volume_max,
            "Volume Step": symbol.volume_step,
            "Path": symbol.path
        }

        print("\n----------------------------------------")

        for key, value in info.items():

            print("{}: {}".format(key, value))

    print("\n" + "=" * 90)
    print("SCAN COMPLETED")
    print("=" * 90)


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
            raise RuntimeError(
                "Cannot read account information."
            )

        print("Connected to MT5")
        print("Server:", account.server)
        print("Account:", account.login)

        scan_symbols()

    except Exception as error:

        print("\nERROR:", error)

    finally:

        mt5.shutdown()
