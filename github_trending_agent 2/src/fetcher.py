import re
import requests
from bs4 import BeautifulSoup
from datetime import date
from .config import REQUEST_TIMEOUT, USER_AGENT
from .models import TrendingRepo

BASE_URL = "https://github.com/trending"

def parse_count(text):
    if not text:
        return None
    match = re.search(r"(\d+(?:\.\d+)?)\s*([kKmM]?)", text.replace(",", ""))
    if not match:
        return None
    value = float(match.group(1))
    suffix = match.group(2).lower()
    if suffix == "k":
        value *= 1_000
    elif suffix == "m":
        value *= 1_000_000
    return int(value)

def fetch_trending(period="daily", snapshot_date=None):
    """Fetch all-language GitHub Trending. period is daily, weekly, or monthly."""
    if period not in {"daily", "weekly", "monthly"}:
        raise ValueError("period must be daily, weekly, or monthly")
    response = requests.get(
        BASE_URL,
        params={"since": period},
        headers={"User-Agent": USER_AGENT, "Accept": "text/html"},
        timeout=REQUEST_TIMEOUT,
    )
    response.raise_for_status()
    soup = BeautifulSoup(response.text, "html.parser")
    articles = soup.select("article.Box-row")
    if not articles:
        raise RuntimeError(
            "No Trending cards parsed. GitHub may have changed its HTML or blocked the request. "
            "Inspect the saved HTML and update fetcher.py selectors."
        )

    day = snapshot_date or date.today()
    repos = []
    for rank, article in enumerate(articles, start=1):
        # GitHub has used both h1 and h2 for repository headings.
        heading = article.select_one("h1 a[href], h2 a[href]")
        if not heading:
            continue
        href = heading.get("href", "").strip()
        full_name = "/".join(part for part in href.split("/") if part)
        if full_name.count("/") != 1:
            continue

        desc_node = article.select_one("p")
        lang_node = article.select_one('[itemprop="programmingLanguage"]')
        star_node = article.select_one('a[href$="/stargazers"]')
        fork_node = article.select_one('a[href$="/forks"]')
        period_node = article.select_one(".d-inline-block.float-sm-right")

        repos.append(TrendingRepo(
            snapshot_date=day,
            period=period,
            rank=rank,
            full_name=full_name,
            url="https://github.com/" + full_name,
            description=desc_node.get_text(" ", strip=True) if desc_node else "",
            language=lang_node.get_text(" ", strip=True) if lang_node else "",
            stars_total=parse_count(star_node.get_text(" ", strip=True)) if star_node else None,
            forks_total=parse_count(fork_node.get_text(" ", strip=True)) if fork_node else None,
            stars_period=parse_count(period_node.get_text(" ", strip=True)) if period_node else None,
        ))
    if not repos:
        raise RuntimeError("Trending page loaded, but no repository records were recognized.")
    return repos
