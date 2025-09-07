from stock_analysis.config import Config
from stock_analysis.scheduler import schedule_job


if __name__ == "__main__":
    config = Config()
    schedule_job(config)
