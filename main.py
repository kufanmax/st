from stock_analysis.config import Config
from stock_analysis.scheduler import schedule_job
from stock_analysis.logger import setup_logging


if __name__ == "__main__":
    config = Config()
    setup_logging(config.LOG_LEVEL)
    schedule_job(config)
