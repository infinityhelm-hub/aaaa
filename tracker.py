#!/usr/bin/env python3
"""
Twitter Stock Profit Tracker
Scans a Twitter/X account's posts for $TICKER mentions and checks
whether acting on them (buying at post date, selling N days later)
would have been profitable.
"""

import argparse
import asyncio
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import requests
from rich.console import Console
from rich.table import Table
from rich import box
from twscrape import API, gather

console = Console()

TICKER_RE = re.compile(r'\$([A-Z]{1,5})\b')


@dataclass
class Mention:
    tweet_id: int
    date: datetime
    text: str
    ticker: str
    buy_price: float | None
    sell_price: float | None
    sell_date: datetime | None

    @property
    def profit_pct(self) -> float | None:
        if self.buy_price and self.sell_price:
            return (self.sell_price - self.buy_price) / self.buy_price * 100
        return None

    @property
    def result_label(self) -> str:
        pct = self.profit_pct
        if pct is None:
            return "[dim]N/A[/dim]"
        if pct > 0:
            return f"[green]+{pct:.2f}%[/green]"
        if pct < 0:
            return f"[red]{pct:.2f}%[/red]"
        return f"[yellow]{pct:.2f}%[/yellow]"


def get_stock_price(ticker: str, date: datetime) -> float | None:
    """Return the closing price of a stock on or just after the given date."""
    # Use Yahoo Finance chart API directly — avoids the yfinance/multitasking dep issue
    start = date.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=7)
    period1 = int(start.timestamp())
    period2 = int(end.timestamp())
    url = (
        f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
        f"?interval=1d&period1={period1}&period2={period2}"
    )
    headers = {"User-Agent": "Mozilla/5.0"}
    try:
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        closes = (
            data.get("chart", {})
                .get("result", [{}])[0]
                .get("indicators", {})
                .get("quote", [{}])[0]
                .get("close", [])
        )
        closes = [c for c in closes if c is not None]
        if not closes:
            return None
        return float(closes[0])
    except Exception:
        return None


async def fetch_tweets(username: str, limit: int) -> list:
    """Fetch up to `limit` tweets from the given username using twscrape."""
    api = API()
    # twscrape can work without credentials for basic scraping (guest mode)
    # but adding accounts improves reliability. We try guest mode first.
    tweets = await gather(api.user_tweets_and_replies(
        await _get_user_id(api, username), limit=limit
    ))
    return tweets


async def _get_user_id(api: API, username: str) -> int:
    user = await api.user_by_login(username)
    if user is None:
        console.print(f"[red]User '{username}' not found.[/red]")
        sys.exit(1)
    return user.id


def extract_tickers(text: str) -> list[str]:
    return list(dict.fromkeys(TICKER_RE.findall(text.upper())))  # unique, ordered


def analyse(tweets: list, days: int, max_tweets: int) -> list[Mention]:
    mentions: list[Mention] = []
    seen = 0
    for tweet in tweets:
        if seen >= max_tweets:
            break
        tickers = extract_tickers(tweet.rawContent)
        if not tickers:
            continue
        seen += 1
        for ticker in tickers:
            tweet_date = tweet.date.astimezone(timezone.utc)
            sell_date = tweet_date + timedelta(days=days)

            console.print(f"  Fetching [cyan]{ticker}[/cyan] prices for tweet {tweet.id}…")
            buy_price = get_stock_price(ticker, tweet_date)
            sell_price = (
                get_stock_price(ticker, sell_date)
                if sell_date <= datetime.now(timezone.utc)
                else None
            )

            mentions.append(Mention(
                tweet_id=tweet.id,
                date=tweet_date,
                text=tweet.rawContent[:120].replace("\n", " "),
                ticker=ticker,
                buy_price=buy_price,
                sell_price=sell_price,
                sell_date=sell_date,
            ))
    return mentions


def print_report(username: str, days: int, mentions: list[Mention]) -> None:
    console.print()
    table = Table(
        title=f"@{username} — stock mentions & {days}-day outcome",
        box=box.ROUNDED,
        show_lines=True,
    )
    table.add_column("Date", style="dim", no_wrap=True)
    table.add_column("Ticker", style="bold cyan", justify="center")
    table.add_column("Buy Price", justify="right")
    table.add_column("Sell Date", style="dim", no_wrap=True)
    table.add_column("Sell Price", justify="right")
    table.add_column("Result", justify="right")
    table.add_column("Tweet (truncated)", overflow="fold", max_width=60)

    wins = losses = skipped = 0
    for m in mentions:
        if m.buy_price is None:
            buy_str = "[dim]N/A[/dim]"
        else:
            buy_str = f"${m.buy_price:.2f}"

        if m.sell_price is None:
            sell_str = "[dim]pending[/dim]"
        else:
            sell_str = f"${m.sell_price:.2f}"

        sell_date_str = m.sell_date.strftime("%Y-%m-%d") if m.sell_date else "—"

        pct = m.profit_pct
        if pct is None:
            skipped += 1
        elif pct >= 0:
            wins += 1
        else:
            losses += 1

        table.add_row(
            m.date.strftime("%Y-%m-%d"),
            f"${m.ticker}",
            buy_str,
            sell_date_str,
            sell_str,
            m.result_label,
            m.text,
        )

    console.print(table)

    total = wins + losses
    if total > 0:
        win_rate = wins / total * 100
        console.print(
            f"\n[bold]Summary:[/bold] {wins} wins / {losses} losses / {skipped} pending  "
            f"— win rate [{'green' if win_rate >= 50 else 'red'}]{win_rate:.1f}%[/]"
        )
    else:
        console.print("\n[yellow]No completed trades to summarise.[/yellow]")


async def main_async(args: argparse.Namespace) -> None:
    console.print(f"\n[bold]Fetching tweets for @{args.username}…[/bold]")
    tweets = await fetch_tweets(args.username, limit=args.limit)
    console.print(f"Retrieved [cyan]{len(tweets)}[/cyan] tweets. Analysing…\n")

    mentions = analyse(tweets, days=args.days, max_tweets=args.limit)
    if not mentions:
        console.print("[yellow]No stock ticker mentions found ($TICKER format).[/yellow]")
        return

    print_report(args.username, args.days, mentions)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Track whether a Twitter account's stock picks were profitable.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python tracker.py DeepFuckingValue --days 30
  python tracker.py elonmusk --days 7 --limit 50
        """,
    )
    parser.add_argument("username", help="Twitter/X username (without @)")
    parser.add_argument(
        "--days",
        type=int,
        default=30,
        help="Days after tweet to measure the stock price (default: 30)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Maximum number of tweets to fetch (default: 100)",
    )
    args = parser.parse_args()

    if args.days <= 0:
        parser.error("--days must be a positive integer")
    if args.limit <= 0:
        parser.error("--limit must be a positive integer")

    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
