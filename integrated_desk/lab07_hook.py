"""Check the saved Lab 07 worksheet and its declared evidence.

Each visible claim is a bullet: "- label: value [source: rule]".
A label used in an expression must be an identifier, such as after_tax_earnings.
Supported rules:
  tag|tag name|start (or -)|end|accession|unit
  line|saved text file|accession|line number|section
  method|key
  price
  volume
  calc|expression name
A calculation ends with a visible "[arithmetic: ... = ...]" clause. It reads
previously checked, visible inputs. Method JSON contains
"constants" and "formulas" objects. The price JSON is the closes reader output.
A filings JSON object maps saved text basenames to filing accession numbers.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from decimal import InvalidOperation
from statistics import median

from desk_verifier import SavedEvidence, arithmetic, dec

AMOUNT = r"(?:[-−]?\$?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?%?)"
CLAIM = re.compile(
    rf"^- (?P<label>[a-z][a-z_]*): (?P<amount>{AMOUNT}) "
    r"\[source: (?P<rule>[^\[\]\n]+)\]"
    r"(?: \[arithmetic: (?P<display>[^\[\]\n]+)\])?"
    r"(?: \((?:historical|pro forma|reported after the spin)\))?$"
)
IDENTIFIER = re.compile(
    r"\b(?:\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})?)?"
    r"|\d{10}-\d{2}-\d{6})\b"
    r"|\[[^\]\n]+\]\(https://[^()\s]+\)"
    r"|\b(?:Form\s+(?:10|4)(?:/A)?|(?:Form\s+)?10-[QK](?:/A)?|(?:line|L)\s*\d+)\b",
    re.IGNORECASE,
)
FORMULA = {"owner_cash_flow": "after_tax_earnings + depreciation - capital_spending"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path else {}


def filing_line_matches(evidence, document, accession, line, amount, documents):
    path = Path(document)
    if path.name != document or path.suffix != ".txt" or documents.get(document) != accession:
        return False
    text = evidence.texts.get(path.stem, "").splitlines()
    index = int(line) - 1
    if not 0 <= index < len(text):
        return False
    line_text = text[index]
    line_text = re.sub(r"\(\s*(\$?\s*[\d,.]+)\s*\)", r"-\1", line_text)
    shares = re.findall(rf"(?<![\w.,]){AMOUNT}(?![\w.,])", line_text)
    return any(dec(token) == dec(amount) and token.endswith("%") == amount.endswith("%")
               for token in shares)


def check_claim(label, amount, rule, display, evidence, method, reader, documents, checked):
    kind, *args = rule.split("|")
    if kind == 'insider':
        from worksheet_sources import audit_insiders
        field, = args
        totals=audit_insiders(evidence.folder)
        if field!=label or field not in totals or dec(totals[field])!=dec(amount):
            raise ValueError('Insider count or shares differ from the original Form 4 XML')
        return
    if display is not None and kind != "calc":
        raise ValueError("arithmetic requires a calculation source")
    if kind == "tag":
        tag, start, end, filing, unit = args
        row = evidence.tag_row({
            "entity": "subject", "tag": tag, "period_start": None if start == "-" else start,
            "period_end": end, "filing": filing, "unit": unit,
        })
        if unit and row and dec(amount) == dec(row["val"]):
            return
        raise ValueError(f"{amount} does not match {tag}, {start} to {end}, {filing}, {unit}")
    if kind == "line":
        document, filing, line, section = args
        if section and filing_line_matches(evidence, document, filing, line, amount, documents):
            return
        raise ValueError(f"{amount} is not in {filing}, {section} (saved line {line})")
    if kind == "method":
        key, = args
        expected = method.get("constants", {})[key]
        if dec(expected) == dec(amount) and str(expected).endswith("%") == amount.endswith("%"):
            return
        raise ValueError(f"{amount} differs from method constant {key}")
    if kind == "price" and not args:
        if reader.get("price_field") == "Close" and reader.get("adjusted") is False:
            if dec(reader["close"]) == dec(amount) and not amount.endswith("%"):
                return
        raise ValueError(f"{amount} does not match the saved reader's regular close")
    if kind == "volume" and not args:
        bars = reader["bars"]
        sessions = int(method["constants"]["liquidity_sessions"])
        dates = [bar["date"] for bar in bars]
        if len(dates) != sessions or dates != sorted(set(dates)) or dates[-1] != reader["trading_date"]:
            raise ValueError("reader does not contain the required complete session window")
        if dec(bars[-1]["close"]) != dec(reader["close"]):
            raise ValueError("reader close differs from the last bar")
        products = [dec(bar["close"]) * dec(bar["volume"]) for bar in bars]
        if any(product <= 0 for product in products):
            raise ValueError("invalid market data")
        if not amount.endswith("%") and dec(amount) == median(products):
            return
        raise ValueError(f"{amount} does not match the median recomputed from the reader's close and volume")
    if kind == "calc":
        name, = args
        if name != label:
            raise ValueError("the calculation name differs from its worksheet label")
        expression = FORMULA.get(name) or method.get("formulas", {})[name]
        inputs = [{"name": key, "value": value} for key, value in checked.items()]
        expected, expected_display = arithmetic(expression, inputs)
        if dec(expected) != dec(amount):
            raise ValueError(f"{amount} differs from {expected}, recomputed from the printed inputs")
        if display != expected_display:
            raise ValueError(f"printed arithmetic differs from {expected_display}")
        return
    raise ValueError(f"unknown source type {kind}")


def verify(worksheet, evidence, method, reader, filings):
    completed=method.get('worksheet_version')=='completed-cash-value-v1'
    if completed:
        try:
            from worksheet_sources import audit_supplement,audit_market,audit_insiders,read
            audit_supplement(evidence.folder)
            audit_market(evidence.folder,reader,int(method['constants']['liquidity_sessions']))
            audit_insiders(evidence.folder)
            rules=read(evidence.folder/'worksheet_rules.json')
            from worksheet_sources import release_cash
            cash=release_cash(evidence.folder)
            if read(evidence.folder/'release_cash_receipt.json')!=cash:
                raise ValueError('Release cash receipt differs from original table and unit caption')
            for source,target in [('low_rate','low_rate'),('mid_rate','mid_rate'),('minimum_discount','minimum_discount'),('maximum_participation','maximum_participation')]:
                if dec(method['constants'][target])!=dec(rules[source])*100:raise ValueError('Supplied worksheet rule was changed: '+source)
            if dec(method['constants']['purchase_size'])!=dec(rules['purchase_size_USD']) or int(method['constants']['liquidity_sessions'])!=int(rules['liquidity_sessions']):raise ValueError('Supplied purchase size or liquidity window changed')
        except Exception as exc:
            yield 'refused: source evidence audit, '+str(exc)
    checked = {}
    for line_number, line in enumerate(worksheet.splitlines(), 1):
        match = CLAIM.fullmatch(line)
        if match is None:
            remaining = IDENTIFIER.sub("", line)
            if re.search(r"\d", remaining) or "[source:" in line:
                yield f"refused: line {line_number}, unsupported or malformed numeric claim"
            continue
        label, amount, rule, display = match.group("label", "amount", "rule", "display")
        try:
            if label in checked:
                raise ValueError(f"duplicate numeric label {label}")
            check_claim(label, amount, rule, display, evidence, method, reader, filings, checked)
            checked[label] = dec(amount)
        except (ValueError, KeyError, TypeError, InvalidOperation, ArithmeticError, SyntaxError) as exc:
            yield f"refused: line {line_number}, {exc}"
    if completed:
        try:
            from worksheet_sources import read
            result=read(evidence.folder/'worksheet_result.json');judgment=read(evidence.folder/'worksheet_judgment_output.json')
            response=read(evidence.folder/'worksheet_judgment_response.json')
            if json.loads(response['choices'][0]['message']['content'])!=judgment:raise ValueError('Worksheet judgment differs from the saved actual model response')
            from worksheet_skill import apply_review
            judgment=apply_review(evidence.folder,judgment)
            required={'after_tax_earnings','depreciation','capital_spending','annual_gaap_diluted_eps','owner_cash_flow','common_shares',
                'current_total_debt','preferred_claim','low_rate','mid_rate','minimum_discount','low_common_equity','mid_common_equity',
                'low_common_value_per_share','mid_common_value_per_share','close','price_to_low_case','low_case_discount_pct',
                'maximum_purchase_price','historical_annual_pe','purchase_size','liquidity_sessions','maximum_participation',
                'median_daily_dollar_volume','purchase_share_pct','filings_count','purchases_count','purchased_shares'}
            if not required<=set(checked):raise ValueError('Completed worksheet omits required checked inputs or calculations: '+', '.join(sorted(required-set(checked))))
            if set(checked)!=set(result['records']) or any(dec(result['records'][k]['value'])!=v for k,v in checked.items()):raise ValueError('Worksheet result values differ from visible checked worksheet amounts')
            if (checked['release_cash_thousands']!=dec(cash['cash']['value'])
                    or checked['release_short_investments_thousands']!=dec(cash['short_investments']['value'])
                    or checked['filing_unit_scale']!=1000
                    or checked['cash_and_short_investments']!=dec(cash['sum_USD'])):
                raise ValueError('Cash sum, unit conversion or current-period column differs from saved release')
            liquidity=checked['purchase_share_pct']<=checked['maximum_participation']
            discount=checked['low_case_discount_pct']>=checked['minimum_discount']
            if judgment['release_view']!=('more' if discount else 'less'):raise ValueError('Exercise direction does not follow the saved low-case entry screen')
            conviction='high' if liquidity and discount and not judgment['material_uncertainty'] else 'low'
            if (result['conviction']!=conviction or result['liquidity_passed']!=liquidity or result['entry_screen_passed']!=discount
                    or result['view']!=judgment['release_view']):raise ValueError('Worksheet view, conviction or entry/liquidity result violates saved policy')
            if 'View: '+judgment['release_view']+' than the reference price.' not in worksheet or 'Conviction: '+conviction+'.' not in worksheet:raise ValueError('Visible worksheet view differs from saved checked judgment')
            if 'Record status: practice / after.' not in worksheet or 'Retrospective designated-company exercise.' not in worksheet:raise ValueError('Worksheet is missing its retrospective exercise treatment')
        except Exception as exc:
            yield 'refused: worksheet completion policy, '+str(exc)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check visible amounts in the saved Lab 07 worksheet.")
    parser.add_argument("run", type=Path)
    parser.add_argument("worksheet", type=Path)
    parser.add_argument("--method", type=Path)
    parser.add_argument("--reader", type=Path)
    parser.add_argument("--filings", type=Path)
    args = parser.parse_args(argv)
    try:
        if not args.run.is_dir():
            raise ValueError(f"saved run does not exist: {args.run}")
        worksheet = args.worksheet.read_text(encoding="utf-8")
        if not worksheet.strip():
            raise ValueError("worksheet is empty")
        filing_data=read_json(args.filings)
        filing_data=filing_data.get('filings',filing_data)
        errors = list(verify(
            worksheet, SavedEvidence(args.run), read_json(args.method),
            read_json(args.reader), filing_data,
        ))
    except (OSError, ValueError) as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    for error in errors:
        print(error, file=sys.stderr)
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
