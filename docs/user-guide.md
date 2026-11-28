# User guide

## Import data and build a watchlist

Set a symbol, timeframe and a unique source name in Settings before importing a CSV. Use one file per symbol and timeframe. Columns are `timestamp,open,high,low,close,volume` with optional `bid,ask`. Timestamp is the completed bar close in ISO 8601 with an explicit UTC offset. Decimal points use periods. Supply raw, unadjusted prices if you plan to apply corporate actions. Symbols may be stocks, ETFs, FX, indices, commodities, metals and CFDs. Research views accept these categories. Paper orders require USD cash stocks or ETFs registered through the example watchlist template. Use the enabled column to disable instruments. Leave the watchlist field blank to use all enabled metadata entries. Specify category and exchange in that file to organize groups.

Alpha Vantage uses an optional free key saved in Windows Credential Manager and retrieves historical daily bars. Provider requests and a retry allowance are capped conservatively within the free tier. Historical Alpha Vantage data, standard CSV imports and synthetic bars stay outside the actionable manual workflow. Daily data from the provider uses a date label at midnight UTC for research. Use only datasets you have permission to store and analyze. A native streaming real-time feed requires a new adapter.

The reviewed real-time CSV importer requires manual attestation of source, mapping and executable bid and ask. The gate checks the latest 60 bars for completeness, source class and continuity. It blocks session interruptions, including overnight gaps, until the required continuous history becomes available. For XTB plans, the displayed expiry is at most two minutes from creation and fifteen minutes from the bar timestamp. An expired quote, changed holdings, an invalidated entry, or STOP requires a fresh plan.

## Modes and accounts

**Monitoring** shows analyses and data rejection reasons. **Paper Trading** advances a persistent virtual portfolio one timestamp at a time when you select replay or schedule an interval. It uses only historical, delayed or synthetic bars. A paper account is bound to its source, timeframe and symbol set when replay first starts. Make a backup and open a fresh database for a different paper portfolio. **XTB Manual** reads reconciled account inputs and displays reviewed limit-buy plans for eligible signals. You perform any transaction in xStation yourself.

For XTB history, export the Excel report from xStation and select it in Transaction History. The application archives non-empty report rows, retaining worksheet names and cells and suppressing repeated identical rows. Inspect account, order IDs and currencies in the report before using it for human reconciliation. To update positions and balances, copy the JSON template, put in your base-currency cash, total equity, start-of-day equity, start-of-week equity, maximum marked equity and the actual review timestamp. Set `pending_orders_reviewed` to true after checking pending orders. Enter each position in `positions` by exactly matching its xStation symbol and adding `qty`, `mark`, `sector`, `currency` and `leveraged`. The supported scope is unleveraged USD cash-stock planning on USD accounts. Review the instrument mapping in Settings, import the snapshot, switch to XTB Manual, then request a ticket from Trading Signals. A snapshot expires after 15 minutes. Verify available cash, all pending orders, price and instrument eligibility directly in xStation before placing a limit order. Imported reports do not update cash or positions automatically.

In the simulator, market buys are attempted at the next open, and user limits are eligible at up to five subsequent opens. Visible intrabar lows alone cannot produce a limit fill. Buys consume cash. Protective exits can sell only an existing position, apply costs and may fill partially under liquidity limits. A stop and target touched in one bar resolve to the stop. A gap beyond a stop uses the worse open, plus costs. A trailing stop updates after the close for future bars. STOP cancels new paper entries and persists across restart while allowing protective exits to continue when replay advances.

## Research and operational controls

Use Strategy Manager to set comma-separated active strategies. Combination uses any entry with an exit veto. Indicator functions accept validated period arguments for custom development. Add trusted local Python rules with the registration decorator in a strategy module and import it during startup. Treat strategy code as executable local code.

Backtesting supports same-base-currency portfolios, explicit assumptions JSON, cost proxies, latency, participation limits, dividends and splits supplied at the exact effective bar time. For a split, enter `split` as new shares per old share. For a dividend, enter `dividend` as cash per pre-split share. The simulation credits dividends on the effective bar, adjusts carried positions, and cancels pending orders across actions. Currency conversion is a configurable execution cost on preconverted data. Estimated spreads combine with fee and slippage assumptions and are not tick-by-tick fills. See `examples/backtest.json`.

Walk-forward research selects from three fixed period pairs using minimum sample counts and a risk-adjusted score. It reports in-sample sensitivity, separate out-of-sample results, benchmark price returns, a liquidity and cost stress case, regime results and per-exit bootstrap net P&L percentiles. Open positions are marked at the end. Profit statistics refer to realized sell fills, including partial exits. Default annualization assumes U.S. regular sessions. Benchmarks omit dividends and trading costs.

The AI page trains on the selected symbol. Probabilities and reliability bins are scored on held-out folds. ML strategies require a calibrated probability supplied through the strategy interface. The desktop does not deploy trained models into that interface. News summaries are untrusted analytical text. Ollama receives a bounded selection of public feed entries, has no tools, and cannot change a position or configuration. Calendar accepts timestamped CSV entries. FRED data fetched in the app reflects revised observations and is for current research. Use published vintages for point-in-time research.

## Backups and troubleshooting

Settings creates a consistent SQLite backup without stopping the database. Close QuantDesk before recovery, preserve the existing database and sidecar files together, then start the app with `launch.cmd --db path\to\backup.sqlite`. Run under the original Windows user to decrypt DPAPI records. Store external Excel, JSON and backup files with appropriate filesystem permissions. SQLite logs rotate at 2 MB. Logs and databases live under `%LOCALAPPDATA%\QuantDesk` by default.

- **No chart data**. Verify the symbol, exact source name and timeframe used at import.
- **NO TRADE**. Inspect the data or account rejection reason. A synthetic or historical source can still be replayed.
- **Quota or provider failure**. Wait for quota renewal, verify the endpoint status, or import a local dataset. External requests honor the system HTTPS proxy and decline redirects.
- **Excel report fails**. Export a fresh XLSX from xStation and close it in Excel before importing.
- **Ollama fails**. Check the local daemon on 127.0.0.1:11434 and verify the configured model is installed.
- **CUDA unavailable**. Run the verification printed by the CUDA setup script on the target machine. You can continue using the baseline suite.
- **Windows script blocked**. Run the included script in accordance with the machine's PowerShell execution policy, or create a Python virtual environment and run the documented CLI directly.
