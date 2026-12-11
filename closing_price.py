"""Lab 06: a regular-session close before an aware cutoff; no desk integration."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
import re
import sys


class PriceDataError(ValueError):
    """The expected session, source table or unadjusted close is unavailable."""


@dataclass(frozen=True)
class Session:
    trading_date: date
    close_time: datetime


def aware(value):
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise PriceDataError('Cutoff must be an ISO timestamp with a UTC offset, such as -05:00 or Z.')
    return value


def parse_cutoff(text):
    try:
        return aware(datetime.fromisoformat(text))
    except ValueError as exc:
        raise PriceDataError('Cutoff must be an ISO timestamp with a time zone: '+str(exc)) from None


def last_session(sessions, cutoff):
    """Strict inequality also excludes a session at exactly its closing instant."""
    aware(cutoff)
    eligible = [s for s in sessions if aware(s.close_time) < cutoff]
    if not eligible:
        raise PriceDataError('No completed regular session exists in the supplied calendar before the cutoff.')
    return max(eligible, key=lambda s: s.close_time)


def select_close(sessions, prices, cutoff):
    session = last_session(sessions, cutoff)
    raw = prices.get(session.trading_date)
    try:
        value = Decimal(str(raw))
    except (InvalidOperation, ValueError):
        raise PriceDataError(f'Missing or invalid Close for expected trading date {session.trading_date}.') from None
    if not value.is_finite() or value <= 0:
        raise PriceDataError(f'Missing or invalid Close for expected trading date {session.trading_date}.')
    return session, value


def market_sessions(cutoff, calendar_name, *, now=None):
    # A future cutoff cannot make future sessions complete. Never request a
    # future day's partial bar as a completed close.
    effective = min(aware(cutoff), aware(now or datetime.now(timezone.utc)))
    try:
        import pandas_market_calendars as mcal
    except ImportError:
        raise PriceDataError('Install Lab 06 dependencies: .venv/bin/python -m pip install -r requirements_lab06.txt') from None
    calendar = mcal.get_calendar(calendar_name)
    local_day = effective.astimezone(calendar.tz).date()
    schedule = calendar.schedule(start_date=local_day-timedelta(days=366), end_date=local_day)
    return [Session(index.date(), row['market_close'].to_pydatetime())
            for index, row in schedule.iterrows()], effective


def parse_history(html, trading_date):
    """Read only the literal Close column; never fall back to Adj. Close."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    for table in soup.find_all('table'):
        rows = table.find_all('tr')
        if not rows:
            continue
        headers = [cell.get_text(' ', strip=True) for cell in rows[0].find_all(['th','td'])]
        if headers.count('Date') != 1 or headers.count('Close') != 1:
            continue
        found = []
        for row in rows[1:]:
            cells = [c.get_text(' ', strip=True) for c in row.find_all(['td','th'])]
            if len(cells) != len(headers):
                continue
            try:
                day = datetime.strptime(cells[headers.index('Date')], '%b %d, %Y').date()
            except ValueError:
                continue
            if day == trading_date:
                raw = cells[headers.index('Close')]
                # Reject placeholders, malformed grouping and unexpected units.
                if not re.fullmatch(r'(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?', raw):
                    raise PriceDataError(f'Missing or invalid Close for {trading_date}.')
                found.append(raw.replace(',', ''))
        if len(found) != 1:
            raise PriceDataError(f'Expected exactly one Close for {trading_date}; found {len(found)}. '
                                 'The source may omit this date or limit its historical window; no older price was substituted.')
        return {trading_date: found[0]}
    raise PriceDataError('Source has no recognizable Date/Close table; no adjusted-price fallback is allowed.')


def stock_analysis_prices(ticker, trading_date, calendar_name):
    import requests
    from bs4 import BeautifulSoup
    url = f'https://stockanalysis.com/stocks/{ticker.lower()}/history/'
    try:
        response = requests.get(url, timeout=30, headers={'User-Agent':'FIN67110-Lab06-price-reader/1.0'})
        response.raise_for_status()
    except requests.RequestException:
        raise PriceDataError('Stock Analysis request failed; no price was returned.') from None
    text = BeautifulSoup(response.text, 'html.parser').get_text(' ', strip=True)
    # The calendar must belong to the same US listing. Do not apply a US close
    # time to an unidentified or foreign-market ticker.
    market = re.search(r'\b(NASDAQ|NYSE|NYSEARCA|NYSEAMERICAN):\s*'+re.escape(ticker)+r'\b', text, re.I)
    if not market:
        raise PriceDataError('Source did not identify the requested US-listed ticker; cannot establish its regular session.')
    expected = 'NASDAQ' if market[1].upper() == 'NASDAQ' else 'NYSE'
    if expected != calendar_name:
        raise PriceDataError(f'Source listing requires --calendar {expected}; refusing a calendar mismatch.')
    return parse_history(response.text, trading_date), url


def read_close(ticker, cutoff, *, calendar_name='NYSE', session_reader=None, price_reader=None):
    ticker = ticker.strip().upper()
    if not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,14}', ticker):
        raise PriceDataError('Ticker must be a US stock symbol containing letters, digits, dots or hyphens.')
    if calendar_name not in ('NYSE','NASDAQ'):
        raise PriceDataError('Supported calendars are NYSE and NASDAQ.')
    cutoff = parse_cutoff(cutoff) if isinstance(cutoff, str) else aware(cutoff)
    sessions, effective = (session_reader or market_sessions)(cutoff, calendar_name)
    session = last_session(sessions, effective)
    prices, url = (price_reader or stock_analysis_prices)(ticker, session.trading_date, calendar_name)
    session, close = select_close(sessions, prices, effective)
    return {'ticker':ticker, 'close':str(close), 'trading_date':session.trading_date.isoformat(),
            'regular_session_close':session.close_time.isoformat(), 'cutoff':cutoff.isoformat(),
            'effective_cutoff':effective.isoformat(), 'calendar':calendar_name,
            'price_field':'Close', 'adjusted':False, 'source':'Stock Analysis', 'source_url':url}


def first_close_after(ticker, distribution_date, *, calendar_name='NYSE',
                      session_reader=None, price_reader=None, now=None):
    """First regular-session close on a date strictly AFTER distribution.

    Missing first-session data is an error, never a reason to use a later close.
    The injected session_reader has the same protocol as read_close's adapter.
    """
    ticker = ticker.strip().upper()
    if not re.fullmatch(r'[A-Z][A-Z0-9.-]{0,14}', ticker) or re.search(r'(?:[.-]WI)$',ticker):
        raise PriceDataError('A regular-way US ticker is required; when-issued symbols are not allowed.')
    day = date.fromisoformat(distribution_date) if isinstance(distribution_date,str) else distribution_date
    if isinstance(day,datetime) or not isinstance(day,date):
        raise PriceDataError('Distribution date must be a calendar date.')
    if calendar_name not in ('NYSE','NASDAQ'):
        raise PriceDataError('Supported calendars are NYSE and NASDAQ.')
    now = aware(now or datetime.now(timezone.utc))
    if session_reader:
        sessions, _ = session_reader(now,calendar_name)
    else:
        try:
            import pandas_market_calendars as mcal
        except ImportError:
            raise PriceDataError('Install requirements_lab06.txt for the exchange calendar.') from None
        schedule=mcal.get_calendar(calendar_name).schedule(start_date=day+timedelta(days=1),
                                                          end_date=day+timedelta(days=366))
        sessions=[Session(i.date(),r['market_close'].to_pydatetime()) for i,r in schedule.iterrows()]
    eligible=[s for s in sessions if s.trading_date>day]
    if not eligible:
        raise PriceDataError('No regular session after distribution is available in the calendar.')
    first=min(eligible,key=lambda s:s.trading_date)
    if aware(first.close_time)>=now:
        raise PriceDataError(f'First post-distribution session {first.trading_date} has not completed.')
    prices,url=(price_reader or stock_analysis_prices)(ticker,first.trading_date,calendar_name)
    _,close=select_close([first],prices,now)
    return {'ticker':ticker,'close':str(close),'trading_date':first.trading_date.isoformat(),
            'regular_session_close':first.close_time.isoformat(),'distribution_date':day.isoformat(),
            'calendar':calendar_name,'source':'Stock Analysis','source_url':url,
            'price_field':'Close','adjusted':False,'session':'regular-way, first date after distribution'}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('ticker')
    parser.add_argument('cutoff', help='ISO timestamp with offset, e.g. 2026-11-10T15:00:00-05:00')
    parser.add_argument('--calendar', choices=['NYSE','NASDAQ'], default='NYSE',
                        help='US listing calendar (default NYSE; use NASDAQ for a Nasdaq listing)')
    args = parser.parse_args(argv)
    try:
        result = read_close(args.ticker, args.cutoff, calendar_name=args.calendar)
    except PriceDataError as exc:
        print(json.dumps({'status':'missing_data_or_invalid_input', 'error':str(exc)}), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
