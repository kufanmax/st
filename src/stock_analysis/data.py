from __future__ import annotations

import os
import pandas as pd
import akshare as ak

from .config import Config
from .logger import get_logger


logger = get_logger(__name__)


def get_daily_data(config: Config) -> pd.DataFrame | None:
    """数据获取模块 - 使用akshare获取热门股票数据"""
    logger.info("正在获取今日热门股票...")
    try:
        df = ak.stock_hot_rank_em().head(60)
        rename_map = {k: v for k, v in config.COLUMN_MAP.items() if k in df.columns}
        if rename_map:
            df.rename(columns=rename_map, inplace=True)
        if 'rank' not in df.columns:
            logger.warning("数据源未提供排名信息，将根据行号手动生成排名。")
            df.insert(0, 'rank', df.index + 1)
        df['rank'] = df['rank'].astype('Int64')
        if 'code' not in df.columns:
            logger.error("获取的数据中缺少关键的'代码'(code)列，任务中止。")
            return None
        df['date'] = pd.Timestamp.now().strftime("%Y-%m-%d")
        logger.info("数据获取并清洗成功。")
        return df
    except Exception as e:
        logger.error("获取数据失败，错误: %s", e)
        return None


def load_history(config: Config) -> pd.DataFrame:
    """数据持久化模块(读取)"""
    try:
        df = pd.read_excel(config.HISTORY_FILE)
        if 'rank' in df.columns:
            df['rank'] = df['rank'].astype('Int64')
        return df
    except FileNotFoundError:
        logger.warning("未找到历史文件。首次运行时，将在保存数据步骤中自动创建。")
        return pd.DataFrame()


def save_history(config: Config, history_df: pd.DataFrame, today_df: pd.DataFrame) -> None:
    """数据持久化模块(保存)"""
    updated_df = pd.concat([history_df, today_df], ignore_index=True)
    updated_df.drop_duplicates(subset=['date', 'code'], keep='last', inplace=True)
    updated_df.to_excel(config.HISTORY_FILE, index=False)
    logger.info("历史数据已更新并保存至 %s", config.HISTORY_FILE)


def read_txt_file(file_path: str) -> str:
    """读取TXT文件内容"""
    try:
        with open(file_path, "r", encoding="utf-8") as file:
            return file.read()
    except FileNotFoundError:
        return f"Error: File not found at {file_path}."
    except Exception as e:
        return f"Error: An error occurred while reading the file - {e}"
