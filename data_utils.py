from typing import Any

from config import Config


def get_daily_data(df: Any, config: Config) -> Any:
    """Return top records from *df* according to ``config.TOP_N``.

    The function expects ``df`` to implement a ``head`` method similar to a
    ``pandas.DataFrame``. Only the first ``TOP_N`` rows are returned.
    """
    return df.head(config.TOP_N)
