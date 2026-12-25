"""Tools: news sources, watchlist reader, report file writer."""
from __future__ import annotations

import csv
import html
import io
import json
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlencode, urlsplit

import httpx
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .config import MAX_TICKERS, NEWS_MAX_AGE_DAYS, Settings
from .schemas import Company, NewsItem

TICKER_RE = re.compile(r"^[A-Z]{1,5}([.\-][A-Z]{1,3})?$")
MAX_FILE_BYTES = 100_000

# Code-first lookup; names outside this table go to the LLM in the Resolve node.
KNOWN_COMPANIES: dict[str, tuple[str, str]] = {}
for _ticker, _name, _aliases in [
    ("NVDA", "NVIDIA", "nvidia אנבידיה אנווידיה נבידיה"),
    ("MSFT", "Microsoft", "microsoft מיקרוסופט"),
    ("AAPL", "Apple", "apple אפל"),
    ("GOOGL", "Alphabet (Google)", "google alphabet גוגל אלפאבית"),
    ("AMZN", "Amazon", "amazon אמזון"),
    ("META", "Meta Platforms", "meta facebook מטא פייסבוק"),
    ("TSLA", "Tesla", "tesla טסלה"),
    ("AMD", "Advanced Micro Devices", "amd"),
    ("INTC", "Intel", "intel אינטל"),
    ("TEVA", "Teva Pharmaceutical", "teva טבע"),
    ("NFLX", "Netflix", "netflix נטפליקס"),
    ("CHKP", "Check Point Software", "checkpoint צ'קפוינט"),
]:
    for _alias in [_ticker.lower(), *_aliases.split()]:
        KNOWN_COMPANIES[_alias] = (_ticker, _name)


class SourceError(Exception):
    """The news source could not be reached or returned something unusable."""


class WatchlistError(Exception):
    """`key` selects the user-facing text in messages.py."""

    def __init__(self, key: str):
        super().__init__(key)
        self.key = key


# --- News sources ---------------------------------------------------------

class NewsSource(Protocol):
    name: str

    def fetch(self, company: Company, limit: int) -> list[dict]: ...


def _plain(text: str | None, limit: int) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))
    text = re.sub(r"\s+", " ", text)
    # Control and direction characters could rewrite what the console shows.
    text = re.sub(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def parse_rss(body: bytes, limit: int, now: datetime | None = None) -> list[dict]:
    """Parse RSS, dropping items without a usable link and items that are too old."""
    try:
        root = ElementTree.fromstring(body)
    except (ElementTree.ParseError, DefusedXmlException, ValueError) as error:
        raise SourceError("invalid RSS") from error
    if root.tag != "rss":
        raise SourceError("not an RSS document")
    oldest = (now or datetime.now(timezone.utc)) - timedelta(days=NEWS_MAX_AGE_DAYS)
    items = []
    for node in root.iter("item"):
        title = _plain(node.findtext("title"), 300)
        link = (node.findtext("link") or "").strip()
        if not title or not link.startswith(("https://", "http://")) or re.search(r"[\s<>]", link):
            continue
        source = _plain(node.findtext("source"), 80)
        if source and title.endswith(f" - {source}"):
            title = title[: -len(source) - 3]
        published = ""
        try:
            when = parsedate_to_datetime(node.findtext("pubDate") or "")
            if when.tzinfo is None:
                when = when.replace(tzinfo=timezone.utc)
            if when < oldest:
                continue
            published = when.date().isoformat()
        except ValueError:
            pass
        summary = _plain(node.findtext("description"), 400)
        items.append({
            "title": title,
            "source": source or (urlsplit(link).hostname or "").removeprefix("www."),
            "published": published,
            "link": link,
            # Google News repeats the title as the description; that adds nothing.
            "summary": "" if summary.startswith(title[:60]) else summary,
        })
        if len(items) >= limit:
            break
    return items


def _get(url: str) -> bytes:
    try:
        response = httpx.get(url, timeout=20, follow_redirects=True,
                             headers={"User-Agent": "StockNewsMonitorAgent/1.0 (personal use)"})
        response.raise_for_status()
    except httpx.HTTPStatusError as error:
        code = error.response.status_code
        raise SourceError(f"HTTP {code}" + (", probably blocked by NetFree" if code == 418 else "")) from error
    except httpx.HTTPError as error:
        raise SourceError(type(error).__name__) from error
    return response.content


class GoogleNewsSource:
    name = "Google News RSS"
    url = "https://news.google.com/rss/search"

    def fetch(self, company: Company, limit: int) -> list[dict]:
        ticker, name = company["ticker"], company["company"]
        terms = f'"{name}" {ticker}'.strip() if name and name != ticker else ticker
        query = {"q": f"{terms} stock when:{NEWS_MAX_AGE_DAYS}d", "hl": "en-US", "gl": "US", "ceid": "US:en"}
        return parse_rss(_get(f"{self.url}?{urlencode(query)}"), limit)


class YahooFinanceSource:
    name = "Yahoo Finance RSS"
    url = "https://feeds.finance.yahoo.com/rss/2.0/headline"

    def fetch(self, company: Company, limit: int) -> list[dict]:
        if not company["ticker"]:
            return []
        query = {"s": company["ticker"], "region": "US", "lang": "en-US"}
        return parse_rss(_get(f"{self.url}?{urlencode(query)}"), limit)


class AutoSource:
    """Try each source in order until one returns items."""

    def __init__(self, sources: list[NewsSource]):
        self.sources = sources
        self.name = " / ".join(s.name for s in sources)

    def fetch(self, company: Company, limit: int) -> list[dict]:
        answered = False
        for source in self.sources:
            try:
                items = source.fetch(company, limit)
            except SourceError:
                continue
            answered = True
            if items:
                return items
        if not answered:
            raise SourceError("all sources failed")
        return []


class SnapshotSource:
    """Saved items, so that evals compare models on identical news."""

    def __init__(self, path: str | Path):
        self.name = f"snapshot {Path(path).name}"
        try:
            self.data = json.loads(Path(path).read_text(encoding="utf-8"))["items"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise SourceError(f"cannot read snapshot {path}") from error

    def fetch(self, company: Company, limit: int) -> list[dict]:
        return list(self.data.get(company["ticker"], []))[:limit]


def make_source(settings: Settings) -> NewsSource:
    if settings.news_source == "file":
        return SnapshotSource(settings.news_file)
    if settings.news_source == "google":
        return GoogleNewsSource()
    if settings.news_source == "yahoo":
        return YahooFinanceSource()
    return AutoSource([GoogleNewsSource(), YahooFinanceSource()])


def collect_news(source: NewsSource, companies: list[Company]) -> tuple[list[NewsItem], list[str]]:
    """Fetch, drop exact duplicates and number the items. Returns (items, failed companies)."""
    limit = max(5, min(18, 40 // max(1, len(companies))))
    items: list[NewsItem] = []
    failed: list[str] = []
    seen: set[str] = set()
    for company in companies:
        label = company["ticker"] or company["company"]
        try:
            found = source.fetch(company, limit)
        except SourceError:
            failed.append(label)
            continue
        for raw in found:
            key = re.sub(r"\W+", "", raw["title"].lower())
            if key in seen:
                continue
            seen.add(key)
            items.append(NewsItem(id=f"N{len(items) + 1}", ticker=label, **{
                k: raw.get(k, "") for k in ("title", "source", "published", "link", "summary")}))
    if companies and len(failed) == len(companies):
        raise SourceError("no company could be fetched")
    return items, failed


# --- Watchlist file -------------------------------------------------------

_QUOTED = re.compile(r"""["']([^"']+\.(?:txt|csv))["']""", re.I)
_WINDOWS = re.compile(r"""[A-Za-z]:[\\/][^"'<>|?*\n]*?\.(?:txt|csv)\b""", re.I)
_UNIX = re.compile(r"""[^\s"',;]+\.(?:txt|csv)\b""", re.I)


def find_path(text: str) -> tuple[str, str] | None:
    """Return (matched text, path) for a .txt/.csv path in the message."""
    for pattern in (_QUOTED, _WINDOWS, _UNIX):
        match = pattern.search(text)
        if match:
            raw = match.group(1) if pattern is _QUOTED else match.group(0)
            path = raw
            if not Path(path).expanduser().is_file():  # Hebrew prefix: "ב-watchlist.txt"
                path = re.sub(r"^[א-ת]{1,3}-", "", path)
            return match.group(0), path
    return None


def read_watchlist(path: str) -> tuple[list[str], int]:
    """Read tickers or company names from .txt/.csv. Returns (names, number left out)."""
    file = Path(path).expanduser()
    if file.suffix.lower() not in {".txt", ".csv"}:
        raise WatchlistError("file_type")
    if not file.is_file():
        raise WatchlistError("file_missing")
    try:
        if file.stat().st_size > MAX_FILE_BYTES:
            raise WatchlistError("file_big")
        raw = file.read_bytes()
    except OSError as error:
        raise WatchlistError("file_unreadable") from error
    for encoding in ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1255"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise WatchlistError("file_unreadable")

    if file.suffix.lower() == ".csv":
        rows = [row for row in csv.reader(io.StringIO(text)) if any(c.strip() for c in row)]
        header = [c.strip().lower() for c in rows[0]] if rows else []
        column = next((i for i, c in enumerate(header) if c in {"ticker", "symbol", "סימול", "company", "חברה"}), None)
        cells = [r[column or 0] for r in (rows if column is None else rows[1:]) if len(r) > (column or 0)]
    else:
        cells = [part for line in text.splitlines() for part in re.split(r"[,;\t]", line.split("#")[0])]

    names: list[str] = []
    skipped = 0
    for cell in cells:
        name = cell.strip().lstrip("$").strip()
        if not name:
            continue
        # Names only: a sentence hidden in the file is not a company.
        if len(name) > 40 or len(name.split()) > 4 or not re.fullmatch(r"[\w .&'\-]+", name):
            skipped += 1
            continue
        if name.isascii() and TICKER_RE.match(name.upper()) and name.lower() not in KNOWN_COMPANIES:
            name = name.upper()
        if name not in names:
            names.append(name)
    if not names:
        raise WatchlistError("file_empty")
    return names[:MAX_TICKERS], skipped + max(0, len(names) - MAX_TICKERS)


# --- Saving ---------------------------------------------------------------

def report_path(folder: Path, companies: list[Company], now: datetime | None = None) -> Path:
    labels = [re.sub(r"[^\w\-]+", "_", c["ticker"] or c["company"]).strip("_") for c in companies]
    stem = "_".join(filter(None, labels))[:60] or "report"
    path = folder / f"{stem}.md"
    if path.exists():  # never overwrite an earlier report
        path = folder / f"{stem}_{(now or datetime.now()).strftime('%Y%m%d_%H%M%S')}.md"
    return path


def write_new_file(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        handle.write(text)
    return path.resolve()
