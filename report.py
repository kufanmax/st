from typing import Any, Tuple

from config import Config
from data_utils import get_daily_data


def generate_report(df: Any, config: Config) -> Tuple[Any, str]:
    """Generate a textual report for the daily data.

    Parameters
    ----------
    df:
        Data source implementing ``head`` and ``len``.
    config:
        Application configuration.

    Returns
    -------
    tuple
        A tuple of the top-N dataframe-like object and a report string that
        references ``config.TOP_N`` and reflects the actual number of rows.
    """
    top_df = get_daily_data(df, config)
    report_text = f"Top {len(top_df)} entries shown (TOP_N={config.TOP_N})."
    return top_df, report_text
