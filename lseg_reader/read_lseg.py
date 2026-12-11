"""Small subprocess backend for LSEG Data Library price history."""
from __future__ import annotations

import json
import math
import os
import re
import sys
from datetime import date, datetime
from typing import Any


def label(value: Any) -> str:
    if isinstance(value, tuple):
        value = " ".join(str(part) for part in value if part is not None)
    return re.sub(r"[^a-z0-9]+", "", str(value).casefold())


def main() -> int:
    if len(sys.argv) != 4:
        print(json.dumps({"rows": []}))
        return 0

    ticker, start_text, end_text = sys.argv[1:]
    app_key = os.environ.get("LSEG_APP_KEY", "").strip()
    if not app_key:
        print(json.dumps({"rows": []}))
        return 0

    import lseg.data as ld
    from lseg.data.discovery import SymbolTypes, convert_symbols

    session = None
    try:
        session = ld.session.desktop.Definition(app_key=app_key).get_session()
        ld.session.set_default(session)
        state = session.open()
        if getattr(state, "name", "") != "Opened":
            print(json.dumps({"rows": []}))
            return 0
        symbol = ticker.strip().upper()
        if "." not in symbol:
            converted = convert_symbols(
                symbols=[symbol],
                from_symbol_type=SymbolTypes.TICKER_SYMBOL,
                to_symbol_types=[SymbolTypes.RIC],
                preferred_country_code="USA",
            )
            ric_column = next(
                (column for column in converted.columns if label(column) == "ric"),
                None,
            ) if converted is not None and not converted.empty else None
            if ric_column is None:
                print(json.dumps({"rows": []}))
                return 0
            rics = sorted({str(value).strip() for value in converted[ric_column].dropna() if str(value).strip()})
            if len(rics) != 1:
                print(json.dumps({"rows": []}))
                return 0
            symbol = rics[0]

        frame = ld.get_history(
            universe=symbol,
            fields=["TR.PriceClose", "TR.Volume"],
            interval="daily",
            start=date.fromisoformat(start_text).isoformat(),
            end=date.fromisoformat(end_text).isoformat(),
        )
        if frame is None or frame.empty:
            print(json.dumps({"rows": []}))
            return 0

        columns = list(frame.columns)
        date_column = next((column for column in columns if label(column) in {"date", "trpriceclosedate", "tradedate", "pricedate"}), None)
        close_column = next((column for column in columns if label(column) in {"priceclose", "trpriceclose", "close", "trdprc1"}), None)
        volume_column = next((column for column in columns if label(column) in {"volume", "trvolume", "vol"}), None)
        if close_column is None:
            candidates = [column for column in columns if column != date_column and column != volume_column]
            close_column = candidates[0] if len(candidates) == 1 else None
        if close_column is None:
            print(json.dumps({"rows": []}))
            return 0

        rows = []
        for index, row in frame.iterrows():
            raw_date = row[date_column] if date_column is not None else index
            if isinstance(raw_date, (datetime, date)):
                day = raw_date.date() if isinstance(raw_date, datetime) else raw_date
            else:
                try:
                    day = date.fromisoformat(str(raw_date)[:10])
                except ValueError:
                    continue
            try:
                close = float(str(row[close_column]).replace(",", "").strip())
            except (TypeError, ValueError):
                continue
            if math.isfinite(close) and close > 0:
                item: dict[str, Any] = {"date": day.isoformat(), "close": close}
                if volume_column is not None and volume_column in row and row[volume_column] is not None:
                    try:
                        raw_vol = str(row[volume_column]).replace(",", "").strip()
                        vol = float(raw_vol)
                        if math.isfinite(vol) and vol > 0:
                            item["volume"] = int(vol) if vol.is_integer() else vol
                    except (TypeError, ValueError):
                        pass
                rows.append(item)
        print(json.dumps({"rows": rows}, allow_nan=False))
        return 0
    finally:
        if session is not None:
            try:
                session.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
