# QuantDesk

QuantDesk is a local PySide6 desktop application for market research, paper replay and manually reviewed xStation instructions. It starts in **Paper Trading** mode with a synthetic dataset labeled DEMO. The Windows installation needs Python 3.12 x64. Models, calculations and persistent state run locally.

## Install and open on Windows 11

1. Extract the entire archive to a writable folder.
2. Install Python 3.12 x64 with the Windows Python Launcher.
3. Run `install.cmd`. This installer uses Windows Command Prompt and does not require running a PowerShell script.
4. Run `launch.cmd`. In **Paper Trading**, select **Replay one bar per instrument** to step forward, or configure a scan interval in **Settings**.

`setup.ps1 -EnableStartup` creates a shortcut in your Windows Startup folder. Remove that shortcut to disable startup. To enable XGBoost, run `.venv\Scripts\python.exe -m pip install -r requirements-xgboost.txt`. To enable the PyTorch CUDA suite on an RTX 5070 Ti, run `setup-cuda.ps1` after installing a compatible NVIDIA driver. It installs the CUDA 12.8 build and verifies a CUDA tensor operation. CPU research needs no GPU packages. Local summaries require Ollama and a locally installed model, defaulting to `qwen2.5:7b`. Set `QUANTDESK_OLLAMA_MODEL` to use another installed model.

## Reproducible examples

```powershell
.venv\Scripts\python.exe -m quantdesk --db example.sqlite example
.venv\Scripts\python.exe -m quantdesk --db example.sqlite research
.venv\Scripts\python.exe -m quantdesk --db example.sqlite replay --steps 60
.venv\Scripts\python.exe -m quantdesk --db example.sqlite train
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

These commands use generated research fixtures. Their outputs measure behavior on test inputs. They give no evidence of actual strategy profitability. To initialize a database without inserting demo bars, run `initialize-db.ps1`.

## Repository layout

```text
quantdesk/            Python package and CLI
  market.py         Bar schema, CSV ingestion and source gating
  providers.py      Alpha Vantage, publisher RSS, FRED and Ollama
  instruments.py    Watchlist metadata and eligibility
  indicators.py     Causal technical features
  strategies.py     Strategy registry and decision composition
  risk.py           Decimal sizing and circuit breakers
  broker.py         Broker interface and paper ledger
  xtb.py            Offline report and snapshot adapter
  protection.py     Windows DPAPI for brokerage records
  backtest.py       Portfolio simulation and research
  ml.py, deep.py    Calibrated research baselines and sequence models
  store.py          SQLite and audit storage
  service.py        Application workflows
  gui.py            Desktop and background worker
tests/              Unit and integration tests
examples/           Synthetic OHLCV and configuration templates
docs/               Architecture, user guide and verification
```

Read [the user guide](docs/user-guide.md) for file formats, reconciliation and risk assumptions. Read [architecture and acceptance](docs/architecture.md) for provider sources and the data flow. Read [verification and limitations](docs/verification.md) before relying on any real-world workflow.
