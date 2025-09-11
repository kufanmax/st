from dataclasses import dataclass

@dataclass
class Config:
    """Application configuration."""
    TOP_N: int = 30
