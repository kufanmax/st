import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(__file__)))

from config import Config
from data_utils import get_daily_data
from report import generate_report


class DummyDF(list):
    def head(self, n):
        return DummyDF(self[:n])


def test_get_daily_data_respects_top_n():
    df = DummyDF(range(50))
    config = Config(TOP_N=10)
    top_df = get_daily_data(df, config)
    assert len(top_df) == 10

def test_report_text_matches_data():
    df = DummyDF(range(5))
    config = Config(TOP_N=10)
    top_df, text = generate_report(df, config)
    assert len(top_df) == 5
    assert "TOP_N=10" in text
    assert "Top 5" in text
