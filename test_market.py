
import MetaTrader5 as mt5
from datetime import datetime

if not mt5.initialize():
    print("MT5 initialization failed:", mt5.last_error())
    raise SystemExit

# Check trading permissions
terminal = mt5.terminal_info()
account = mt5.account_info()

print("\n========== PERMISSIONS ==========")
print("Terminal connected:", terminal.connected)
print("Terminal trade allowed:", terminal.trade_allowed)
print("Account trade allowed:", account.trade_allowed)
print("Account expert allowed:", account.trade_expert)

# Find EURUSD symbol
symbols = mt5.symbols_get()

matches = [
    s.name for s in symbols
    if s.name.upper() == "EURUSD"
]

if not matches:
    matches = [
        s.name for s in symbols
        if s.name.upper().startswith("EURUSD")
    ]

if not matches:
    print("\nEURUSD not found!")
    mt5.shutdown()
    raise SystemExit

symbol = matches[0]

print("\n========== MARKET DATA ==========")
print("Symbol:", symbol)

# Make symbol visible
mt5.symbol_select(symbol, True)

# Get latest H1 candles
rates = mt5.copy_rates_from_pos(
    symbol,
    mt5.TIMEFRAME_H1,
    0,
    10
)

if rates is None:
    print("Data error:", mt5.last_error())
else:
    for candle in rates[-5:]:
        print(
            datetime.fromtimestamp(candle["time"]),
            "Open:", candle["open"],
            "High:", candle["high"],
            "Low:", candle["low"],
            "Close:", candle["close"]
        )

# Current market price
tick = mt5.symbol_info_tick(symbol)

if tick:
    print("\nBid:", tick.bid)
    print("Ask:", tick.ask)
    print("Spread:", round(tick.ask - tick.bid, 6))

mt5.shutdown()
