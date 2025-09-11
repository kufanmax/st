# Stock Analysis Project

This project analyzes hot stocks, performs momentum analysis, and sends daily email reports. The codebase is organized into modular components under `src/stock_analysis`:

- `config.py` – central configuration settings.
- `data.py` – data retrieval and persistence utilities.
- `analysis.py` – trend, momentum, and streak analyses.
- `notification.py` – email report generation and delivery.
- `scheduler.py` – orchestrates the daily job and scheduling.
- `logger.py` – configures unified logging across modules.
- `news.py` – fetches daily news summaries for inclusion in reports.

Install dependencies and run:

```bash
pip install -r requirements.txt
python main.py
```

The scheduler fetches news and runs the analysis every weekday at 08:20 (configurable via `Config.SCHEDULE_TIME`).
Logging output defaults to INFO level and can be adjusted via `Config.LOG_LEVEL`.
