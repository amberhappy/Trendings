from dataclasses import dataclass
from datetime import date
from typing import Optional

@dataclass
class TrendingRepo:
    snapshot_date: date
    period: str
    rank: int
    full_name: str
    url: str
    description: str = ""
    language: str = ""
    stars_total: Optional[int] = None
    forks_total: Optional[int] = None
    stars_period: Optional[int] = None
