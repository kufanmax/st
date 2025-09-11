from dataclasses import dataclass

@dataclass
class Config:
    """统一管理所有配置项"""
    HISTORY_FILE: str = 'hot_stocks_history.xlsx'
    NEWS_FILE: str = 'news.txt'
    SENDER_EMAIL: str = '12@qq.com'
    SENDER_PASSWORD: str = 'v'
    RECEIVER_EMAIL: str = '12@qq.com'
    KIMI_API_KEY: str = 'sk-'
    KIMI_BASE_URL: str = 'https://api.moonshot.cn/v1'
    NEWS_FETCH_TIME: str = '08:15'
    ANALYSIS_TIME: str = '08:20'
    LOG_LEVEL: str = 'INFO'
    MOMENTUM_N: int = 10
    MOMENTUM_MA_PERIOD: int = 5
    COLUMN_MAP: dict = None

    def __post_init__(self):
        if self.COLUMN_MAP is None:
            self.COLUMN_MAP = {
                '当前排名': 'rank',
                '代码': 'code',
                '股票名称': 'name',
            }
