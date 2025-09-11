import schedule
import time
import pandas as pd
from datetime import datetime

from .config import Config
from .data import get_daily_data, load_history, save_history, read_txt_file
from .analysis import generate_trend_report_html, analyze_consecutive_streaks_html, perform_momentum_analysis
from .notification import send_email


def run_job(config: Config) -> None:
    """任务主流程，集成了所有分析步骤"""
    print(f"\n[{pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}] === 开始执行多维分析任务 ===")
    today_df = get_daily_data(config)
    if today_df is None:
        print("任务中止，因为数据获取失败。")
        return
    file_path = config.NEWS_FILE
    content = read_txt_file(file_path)
    history_df = load_history(config)
    trend_report = generate_trend_report_html(today_df, history_df)
    consecutive_report = analyze_consecutive_streaks_html(today_df, history_df)
    momentum_report = perform_momentum_analysis(today_df, content, config)
    save_history(config, history_df, today_df)
    send_email(trend_report, consecutive_report, momentum_report, config)
    print(f"[{pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}] === 本次任务执行完毕 ===")


def schedule_job(config: Config) -> None:
    """设置定时任务"""
    for day in [
        schedule.every().monday,
        schedule.every().tuesday,
        schedule.every().wednesday,
        schedule.every().thursday,
        schedule.every().friday,
    ]:
        day.at("16:00").do(run_job, config)
    run_job(config)
    print("定时任务已设置，将在每个工作日下午4点运行。")
    print("="*50)
    print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 启动：进入定时待机循环...")
    while True:
        try:
            print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 循环开始，检查是否有待定任务...")
            schedule.run_pending()
            print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 任务检查完毕，准备休眠 60 秒...")
            time.sleep(60)
            print(f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] 休眠结束，准备进入下一次循环。")
        except KeyboardInterrupt:
            print("\n程序已手动退出。")
            break
