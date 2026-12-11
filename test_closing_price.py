"""Made-up prices and sessions only. Never contact a price service."""
from datetime import date, datetime
from unittest import TestCase, main
from unittest.mock import Mock, patch
from types import SimpleNamespace

from closing_price import (Session, PriceDataError, parse_cutoff, select_close,
                           parse_history, read_close, market_sessions)
from closing_price import stock_analysis_prices


def stamp(text):
    return datetime.fromisoformat(text)


SESSIONS = [Session(date(2026,11,5),stamp('2026-11-05T16:00:00-05:00')),
            Session(date(2026,11,6),stamp('2026-11-06T16:00:00-05:00')),
            Session(date(2026,11,9),stamp('2026-11-09T16:00:00-05:00'))]
PRICES = {date(2026,11,5):'101.25',date(2026,11,6):'102.50',date(2026,11,9):'999.99'}


class ClosingPriceTests(TestCase):
    def test_before_market_close_ignores_same_day_bar(self):
        session, value = select_close(SESSIONS, PRICES, stamp('2026-11-09T15:00:00-05:00'))
        self.assertEqual(session.trading_date,date(2026,11,6))
        self.assertEqual(str(value),'102.50')

    def test_weekend(self):
        session, _ = select_close(SESSIONS, PRICES, stamp('2026-11-08T12:00:00-05:00'))
        self.assertEqual(session.trading_date,date(2026,11,6))

    def test_exact_close_is_excluded_and_utc_is_equivalent(self):
        for cutoff in ['2026-11-06T16:00:00-05:00','2026-11-06T21:00:00+00:00']:
            self.assertEqual(select_close(SESSIONS, PRICES,stamp(cutoff))[0].trading_date,date(2026,11,5))
        self.assertEqual(select_close(SESSIONS,PRICES,stamp('2026-11-06T21:00:00.000001+00:00'))[0].trading_date,date(2026,11,6))

    def test_missing_expected_day_never_silently_returns_older_day(self):
        for value in [None,'NaN','Infinity','0','-1','bad']:
            with self.subTest(value=value),self.assertRaisesRegex(PriceDataError,'2026-11-06'):
                select_close(SESSIONS,{date(2026,11,5):'101',date(2026,11,6):value},stamp('2026-11-08T12:00:00-05:00'))

    def test_missing_calendar_and_naive_cutoff(self):
        with self.assertRaises(PriceDataError):
            select_close([],PRICES,stamp('2026-11-08T12:00:00-05:00'))
        with self.assertRaises(PriceDataError):
            parse_cutoff('2026-11-08T12:00:00')

    def test_early_close(self):
        sessions=SESSIONS[:1]+[Session(date(2026,11,6),stamp('2026-11-06T13:00:00-05:00'))]
        self.assertEqual(select_close(sessions,PRICES,stamp('2026-11-06T14:00:00-05:00'))[0].trading_date,date(2026,11,6))

    def test_unadjusted_column_and_schema_failures(self):
        html='<table><tr><th>Date</th><th>Close</th><th>Adj. Close</th></tr><tr><td>Nov 6, 2026</td><td>102.50</td><td>50.00</td></tr></table>'
        self.assertEqual(parse_history(html,date(2026,11,6)),{date(2026,11,6):'102.50'})
        for bad in [html.replace('<th>Close</th>','<th>Last</th>'),html.replace('Nov 6','Nov 5'),html.replace('102.50','N/A')]:
            with self.assertRaises(PriceDataError):parse_history(bad,date(2026,11,6))

    def test_public_reader_with_injected_made_up_data(self):
        cutoff=stamp('2026-11-09T15:00:00-05:00')
        price_reader=Mock(return_value=(PRICES,'https://example.invalid/history'))
        result=read_close('FAKE',cutoff,session_reader=lambda c,n:(SESSIONS,c),price_reader=price_reader)
        self.assertEqual(result['close'],'102.50');self.assertEqual(result['trading_date'],'2026-11-06')
        self.assertFalse(result['adjusted'])
        price_reader.assert_called_once_with('FAKE',date(2026,11,6),'NYSE')

    def test_calendar_adapter_uses_exchange_timezone_and_caps_future_cutoff(self):
        # A small fake schedule tests the production adapter without installing
        # pandas or consulting an exchange/price service.
        from zoneinfo import ZoneInfo
        close=stamp('2026-11-06T21:00:00+00:00')
        frame=SimpleNamespace(iterrows=lambda:iter([
            (SimpleNamespace(date=lambda:date(2026,11,6)),
             {'market_close':SimpleNamespace(to_pydatetime=lambda:close)})]))
        calendar=SimpleNamespace(tz=ZoneInfo('America/New_York'),schedule=Mock(return_value=frame))
        module=SimpleNamespace(get_calendar=Mock(return_value=calendar))
        now=stamp('2026-11-08T01:00:00+00:00') # Still Saturday in New York.
        with patch.dict('sys.modules',{'pandas_market_calendars':module}):
            sessions,effective=market_sessions(stamp('2026-11-10T12:00:00-05:00'),'NASDAQ',now=now)
        self.assertEqual(effective,now)
        self.assertEqual(sessions[0].close_time,close)
        self.assertEqual(calendar.schedule.call_args.kwargs['end_date'],date(2026,11,7))
        module.get_calendar.assert_called_once_with('NASDAQ')

    def test_source_adapter_and_calendar_mismatch(self):
        import requests
        html=('NASDAQ: FAKE · USD <table><tr><th>Date</th><th>Close</th>'
              '<th>Adj. Close</th></tr><tr><td>Nov 6, 2026</td><td>102.50</td><td>50.00</td></tr></table>')
        response=SimpleNamespace(text=html,raise_for_status=Mock())
        with patch('requests.get',return_value=response) as get:
            prices,url=stock_analysis_prices('FAKE',date(2026,11,6),'NASDAQ')
            self.assertEqual(prices[date(2026,11,6)],'102.50')
            self.assertEqual(get.call_args.args,(url,))
            with self.assertRaisesRegex(PriceDataError,'--calendar NASDAQ'):
                stock_analysis_prices('FAKE',date(2026,11,6),'NYSE')
        with patch('requests.get',side_effect=requests.Timeout):
            with self.assertRaisesRegex(PriceDataError,'request failed'):
                stock_analysis_prices('FAKE',date(2026,11,6),'NASDAQ')


if __name__=='__main__':
    main()
