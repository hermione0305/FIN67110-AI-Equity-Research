"""Fetch optional third-party cross-check data without replacing SEC evidence."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests


PROJECT = Path(__file__).resolve().parents[1]
LSEG_PROJECT = PROJECT / "lseg_reader"
LSEG_READER = LSEG_PROJECT / "read_lseg.py"


def _save(path: Path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


def _fds_request(api_key: str, endpoint: str, params: dict):
    response = requests.get(
        "https://api.financialdatasets.ai" + endpoint,
        headers={"X-API-KEY": api_key}, params=params, timeout=30,
    )
    response.raise_for_status()
    return response.json(), response.url


def fetch_provider_inputs(root: Path, ticker: str, *, fds_key: str, lseg_app_key: str, save_close_receipt=True):
    """Save FDS statement/price snapshots and an LSEG close receipt.

    FDS is a structured-data cross-check. EDGAR remains the authoritative
    source for filed text and the Desk's claim verification.
    """
    root = Path(root)
    folder = root / "inputs" / "provider_sources"
    folder.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now().astimezone().isoformat()
    manifest = {
        "ticker": ticker.upper(), "fetched_at": fetched_at,
        "sec_edgar_role": "authoritative filing text and claim verification",
        "financial_datasets_role": "structured statement and price cross-check only",
        "lseg_role": "dated closing-price source when a valid Workspace receipt is returned",
        "sources": {},
    }
    fds_prices = []
    if fds_key:
        for name, endpoint, params, response_key in (
            ("financial_datasets_income_statements", "/financials/income-statements",
             {"ticker": ticker.upper(), "period": "quarterly", "limit": 4}, "income_statements"),
            ("financial_datasets_prices", "/prices",
             {"ticker": ticker.upper(), "interval": "day", "interval_multiplier": 1,
              "start_date": (date.today() - timedelta(days=14)).isoformat(),
              "end_date": date.today().isoformat()}, "prices"),
        ):
            try:
                payload, request_url = _fds_request(fds_key, endpoint, params)
                _save(folder / f"{name}.json", payload)
                rows = payload.get(response_key, []) if isinstance(payload, dict) else []
                manifest["sources"][name] = {
                    "status": "fetched", "request_url": request_url,
                    "row_count": len(rows), "response_file": f"{name}.json",
                }
                if name == "financial_datasets_prices":
                    fds_prices = rows
            except Exception as exc:
                manifest["sources"][name] = {
                    "status": "unavailable", "error_type": type(exc).__name__,
                    "message": str(exc)[:300],
                }
    else:
        manifest["sources"]["financial_datasets"] = {"status": "not_configured"}

    selected_close = None
    if lseg_app_key:
        lseg_python = LSEG_PROJECT / ".venv" / "bin" / "python"
        if not lseg_python.is_file():
            lseg_python = LSEG_PROJECT / ".venv" / "Scripts" / "python.exe"
        now_et = datetime.now(ZoneInfo("America/New_York"))
        latest_eligible_day = now_et.date() - timedelta(days=1) if now_et.hour < 16 else now_et.date()
        start_day = latest_eligible_day - timedelta(days=14)
        try:
            env = os.environ.copy()
            env["LSEG_APP_KEY"] = lseg_app_key
            result = subprocess.run(
                [str(lseg_python), str(LSEG_READER), ticker.upper(), start_day.isoformat(), latest_eligible_day.isoformat()],
                capture_output=True, text=True, timeout=100, env=env,
            )
            payload = json.loads(result.stdout or "{}")
            rows = payload.get("rows", []) if isinstance(payload, dict) else []
            rows = [row for row in rows if row.get("date") and row.get("close") is not None
                    and row["date"] <= latest_eligible_day.isoformat()]
            rows.sort(key=lambda row: row["date"])
            _save(folder / "lseg_price_history.json", {"rows": rows})
            if result.returncode == 0 and rows:
                selected_close = rows[-1]
                manifest["sources"]["lseg"] = {
                    "status": "fetched", "fields": ["TR.PriceClose", "TR.Volume"],
                    "requested_start": start_day.isoformat(), "requested_end": latest_eligible_day.isoformat(),
                    "selected_close": selected_close, "row_count": len(rows),
                    "response_file": "lseg_price_history.json",
                }
            else:
                manifest["sources"]["lseg"] = {
                    "status": "unavailable", "row_count": len(rows),
                    "error": (result.stderr.strip().splitlines()[-1][:300] if result.stderr.strip()
                              else "Workspace returned no daily close rows."),
                    "response_file": "lseg_price_history.json",
                }
        except Exception as exc:
            manifest["sources"]["lseg"] = {
                "status": "unavailable", "error_type": type(exc).__name__, "message": str(exc)[:300],
            }
    else:
        manifest["sources"]["lseg"] = {"status": "not_configured"}

    if selected_close:
        close_value = float(selected_close["close"])
        matching_fds = next((row for row in fds_prices if row.get("time") == selected_close["date"]), None)
        receipt = {
            "ticker": ticker.upper(), "date": selected_close["date"], "close": close_value,
            "currency": "USD", "source": "LSEG Workspace", "field": "TR.PriceClose",
            "retrieved_at": fetched_at,
        }
        if matching_fds:
            receipt["financial_datasets_cross_check"] = {
                "date": matching_fds.get("time"), "close": matching_fds.get("close"),
                "source": "Financial Datasets historical prices",
            }
        if save_close_receipt:
            _save(root / "inputs" / "closing_price.json", receipt)
            manifest["market_close_receipt"] = "inputs/closing_price.json"
        else:
            manifest["lseg_close_crosscheck"] = receipt
    _save(folder / "manifest.json", manifest)
    return manifest, selected_close
