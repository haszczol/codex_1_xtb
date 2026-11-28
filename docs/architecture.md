# QuantDesk architecture and acceptance criteria

Verified 28 November 2026. [XTB API status](https://www.xtb.com/en/help-center/our-platforms/does-xtb-offer-investment-automation-tools) confirms withdrawal on 14 March 2025. [XTB reporting](https://www.xtb.com/int/help-center/our-platforms-6-4/history-of-cash-operations-web-and-mobile-app) documents Excel history and the lack of quote-history downloads. XTB is an offline reconciliation adapter. Execution uses a separate simulator.

Local CSV is the baseline for licensed market datasets. [Alpha Vantage](https://www.alphavantage.co/support/) offers 25 free requests daily and imposes quote entitlements. Its daily endpoint is a historical research source here. [FRED/ALFRED](https://fred.stlouisfed.org/docs/api/fred/) supports macro series and vintage-aware research. Official publisher RSS supplies news and central bank notices.

Python 3.12, PySide6, pyqtgraph, SQLite WAL, pandas, Decimal, scikit-learn and optional localhost Ollama. One Qt worker thread serializes UI jobs. SQLite write transactions serialize simulation and stop-state changes across processes. Synthetic replay is explicitly labeled. Historical and delayed data cannot produce manual execution tickets.

```mermaid
flowchart LR
  CSV[CSV / historical HTTPS] --> Data[Market data validation]
  Data --> DB[(SQLite)]
  UI[PySide6] --> Worker[Background worker]
  Worker --> Scan[Indicators and strategies]
  DB --> Scan
  Scan --> Risk[Deterministic risk]
  Risk --> Paper[Virtual broker]
  Risk --> Manual[XTB instructions]
  XTB[Excel export / reviewed snapshot] --> DB
  Paper --> DB
  News[Publisher RSS] --> Local[Local model, text output only]
  Local --> UI
  Data --> Research[Backtest and ML]
  Research --> UI
```

Acceptance requires persistent STOP, idempotent order IDs, conservative same-bar stop handling, next-bar execution in backtests, synthetic data provenance, chronological ML separation, no broker network calls, and successful restart from the same database. Windows and CUDA acceptance require the target machine. Financial risks include non-executable marks, gaps through stops, mapping mistakes, stale cash balances, and unmodeled corporate actions and financing. Software risks include untrusted spreadsheets and feeds, secret leakage and concurrent ledger writes.
