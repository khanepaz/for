
import MetaTrader5 as mt5

# Connect to running MT5 terminal
if not mt5.initialize():
    print("MT5 connection failed")
    print(mt5.last_error())
    raise SystemExit

# Account information
account = mt5.account_info()

if account is None:
    print("Account information unavailable")
else:
    print("CONNECTED SUCCESSFULLY")
    print("Login:", account.login)
    print("Server:", account.server)
    print("Balance:", account.balance)
    print("Equity:", account.equity)

# Terminal information
print("Terminal:", mt5.terminal_info())

mt5.shutdown()
