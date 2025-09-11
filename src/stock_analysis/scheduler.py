import schedule
import time
import pandas as pd
from datetime import datetime

from .config import Config
from .data import get_daily_data, load_history, save_history, read_txt_file
from .analysis import generate_trend_report_html, analyze_consecutive_streaks_html, perform_momentum_analysis
from .notification import send_email
from .logger import get_logger
from .news import fetch_news


logger = get_logger(__name__)


def run_job(config: Config) -> None:
    """任务主流程，集成了所有分析步骤"""
    logger.info("[%s] === 开始执行多维分析任务 ===", pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S'))
    today_df = get_daily_data(config)
    if today_df is None:
        logger.error("任务中止，因为数据获取失败。")
        return
    file_path = config.NEWS_FILE
    content = read_txt_file(file_path)
    history_df = load_history(config)
    trend_report = generate_trend_report_html(today_df, history_df)
    consecutive_report = analyze_consecutive_streaks_html(today_df, history_df)
    momentum_report = perform_momentum_analysis(today_df, content, config)
    save_history(config, history_df, today_df)
    send_email(trend_report, consecutive_report, momentum_report, config)
    logger.info("[%s] === 本次任务执行完毕 ===", pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S'))


def schedule_job(config: Config) -> None:
    """设置定时任务"""
    for day in [
        schedule.every().monday,
        schedule.every().tuesday,
        schedule.every().wednesday,
        schedule.every().thursday,
        schedule.every().friday,
    ]:
        day.at(config.NEWS_FETCH_TIME).do(fetch_news, config)
        day.at(config.ANALYSIS_TIME).do(run_job, config)
    fetch_news(config)
    run_job(config)
    logger.info(
        "定时任务已设置，将在每个工作日 %s 获取新闻并在 %s 运行分析。",
        config.NEWS_FETCH_TIME,
        config.ANALYSIS_TIME,
    )
    logger.info("%s", "="*50)
    logger.info("[%s] 启动：进入定时待机循环...", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    while True:
        try:
            logger.info("[%s] 循环开始，检查是否有待定任务...", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            schedule.run_pending()
            logger.info("[%s] 任务检查完毕，准备休眠 60 秒...", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
            time.sleep(60)
            logger.info("[%s] 休眠结束，准备进入下一次循环。", datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
        except KeyboardInterrupt:
            logger.info("程序已手动退出。")
            break
