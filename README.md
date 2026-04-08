# Twitter Stock Profit Tracker

Scans a Twitter/X account for `$TICKER` mentions and checks whether buying at the post date and selling N days later would have been profitable.

## Setup

```bash
pip install -r requirements.txt
```

> **Note:** `twscrape` works in guest mode without credentials, but adding a
> Twitter account dramatically improves reliability and rate limits.
>
> To add an account:
> ```bash
> python -c "
> import asyncio
> from twscrape import API
> async def add():
>     api = API()
>     await api.pool.add_account('username', 'password', 'email', 'email_password')
>     await api.pool.login_all()
> asyncio.run(add())
> "
> ```

## Usage

```
python tracker.py <username> [--days N] [--limit N]
```

| Argument | Default | Description |
|----------|---------|-------------|
| `username` | required | Twitter/X handle (without `@`) |
| `--days` | 30 | Days after the tweet to check the stock price |
| `--limit` | 100 | Max number of tweets to fetch |

## Examples

```bash
# Check if DeepFuckingValue's picks were up 30 days later
python tracker.py DeepFuckingValue --days 30

# Check Elon's stock mentions, selling after 7 days, fetch up to 50 tweets
python tracker.py elonmusk --days 7 --limit 50
```

## How it works

1. Fetches recent tweets from the given account via `twscrape`
2. Scans each tweet for `$TICKER` patterns (e.g. `$AAPL`, `$TSLA`)
3. Looks up the closing stock price on the tweet date using `yfinance`
4. Looks up the closing price N days later
5. Calculates profit/loss % and prints a colour-coded table

Tweets where the sell date is in the future are shown as **pending**.

## Output example

```
╭──────────────────────────────────────────────────────────────────╮
│          @DeepFuckingValue — stock mentions & 30-day outcome      │
├────────────┬────────┬───────────┬────────────┬────────────┬───────┤
│ Date       │ Ticker │ Buy Price │ Sell Date  │ Sell Price │ Result│
├────────────┼────────┼───────────┼────────────┼────────────┼───────┤
│ 2021-01-13 │ $GME   │ $19.95    │ 2021-02-12 │ $50.31     │+152%  │
│ 2021-01-26 │ $GME   │ $76.79    │ 2021-02-25 │ $101.74    │+32%   │
╰────────────┴────────┴───────────┴────────────┴────────────┴───────╯

Summary: 2 wins / 0 losses / 0 pending — win rate 100.0%
```
