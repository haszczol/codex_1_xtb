# Verification and limitations

## Verified in Linux

The test suite exercises database restart and rollback, SQLite backup, price-gap stops, order deduplication, causal features, data provenance, risk sizing and circuit breakers, chronological calibration, allowed network destinations, the untrusted news boundary, backtesting, XTB XLSX import and duplicate suppression, account snapshot validation, and persisted STOP. Offscreen Qt startup exercises the installed PySide6 desktop, worker and chart construction. The synthetic dataset drives the CLI example, walk-forward and ML commands.

## Target acceptance still needed

Windows 11 installation, startup shortcut creation, Credential Manager, DPAPI, real xStation export samples from the user's account, Ollama model behavior and RTX 5070 Ti CUDA have not been exercised here. XLSX tests use generated representative sheets. For Windows acceptance, run the setup and test suite on the target account, verify that a copied backup opens under the original Windows user, run the optional CUDA probe and review the document fields in a real xStation report.

## Production gaps

- Execution stays within USD cash simulation and manual USD stock instructions. Multi-currency ledgers, leverage and short orders require new settlement and margin logic. Forex, indices, commodities and CFDs can be researched from local data.
- Historical replay and reviewed real-time imports use bar data. Market calendars, exchange-aware gap diagnostics, automatic streaming reconnect, continuously marked live portfolios and independent quote entitlement verification require provider-specific integration.
- XLSX imports archive report cells. Transaction-level locale mapping and automated reconciliation are still open. A reviewed snapshot and xStation cross-check are required for manual planning.
- Opportunity sorting uses rule status and symbol. Strategy rankings and profitability claims require independent validation on properly licensed, survivorship-aware data. ML research does not persist deployable model weights or autonomously approve models.
- FRED and two central bank RSS feeds supply optional context. Broader news and corporate event integrations, event-driven risk logic and automatic earnings calendars remain open.
- Manual and paper risk profiles are conservative. Static threshold configuration can tighten the defaults. A stop is an instruction or simulation assumption, and realized loss can be larger than planned.
- DPAPI protects Windows brokerage snapshots, report cells and manual tickets. The SQLite container also contains ordinary research data and audit metadata. The SQLite schema has a version marker and is initialized automatically. Whole-database encryption and additional schema migration paths are outside this release.

## Additional checks

The manual-ticket integration test uses synthetic, test-only fresh timestamps and validates the review gate, instruction construction and persistent STOP. Direct smoke checks fetched Federal Reserve and ECB RSS entries and FRED FEDFUNDS observations. Both the optional XGBoost suite and optional PyTorch LSTM, GRU and Transformer suite completed on CPU. Windows CUDA and Ollama remain target checks.
