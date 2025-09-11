from dataclasses import dataclass
from typing import Optional


@dataclass
class Config:
    """Configuration for stock analysis application."""
    log_level: str = "INFO"
    log_file: Optional[str] = None
