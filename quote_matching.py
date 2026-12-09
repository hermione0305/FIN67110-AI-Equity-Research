"""Presentation-only quote matching; numeric signs and punctuation remain significant."""
import html
import re


def quote_normalized(text):
    text = html.unescape(str(text)).translate(str.maketrans({'\u2010':'-', '\u2011':'-', '\ufe63':'-', '\uff0d':'-'}))
    # Do not merge separate numerical tokens. Minus, en/em dashes and punctuation
    # remain distinct: their equivalence can change a financial meaning.
    text = re.sub(r'(?<=\d)\s+(?=\d)', '\u241f', text)
    return re.sub(r'\s+', '', text)


def quote_matches(quote, original):
    return bool(str(quote).strip()) and quote_normalized(quote) in quote_normalized(original)


# Models often join two parts of one line with "..." or an ellipsis character.
ELLIPSIS = re.compile(r'\.{3,}|\u2026')


def has_ellipsis(quote):
    return bool(ELLIPSIS.search(str(quote)))


def paired_year_sentences(text):
    """Recognize explicit two-year prose with paired shares, price and total.

    Decimal points do not end sentences. Unrecognized formats are not mapped.
    """
    value = r'\$?\d[\d,]*(?:\.\d+)?'
    pattern = re.compile(
        r'During (?P<year1>(?:19|20)\d{2}) and (?P<year2>(?:19|20)\d{2}), '
        r'we repurchased (?P<shares1>'+value+r') and (?P<shares2>'+value+r') shares of common stock, '
        r'at an average price per share of (?P<price1>'+value+r') and (?P<price2>'+value+r'), '
        r'totaling (?P<total1>'+value+r') and (?P<total2>'+value+r')\.')
    for match in pattern.finditer(text):
        yield match


def retains_paired_sentence(quote, original, *, normalized=False):
    transform = quote_normalized if normalized else str
    for match in paired_year_sentences(original):
        # Any quoted value from a paired sentence needs the full sentence.
        values = [match[k] for k in ('shares1','shares2','price1','price2','total1','total2')]
        if any(re.search(r'(?<![\d,.])'+re.escape(v)+r'(?![\d,.])', quote) for v in values):
            if transform(match[0]) not in transform(quote):
                return False
    return True


def direct_quote_matches(quote, original):
    """Model-authored direct quotes must be literal contiguous saved excerpts."""
    return (bool(str(quote).strip()) and quote in original
            and retains_paired_sentence(quote, original))


def paired_quarter_sentences(text):
    """Exact two-year quarter distributions, with explicit parallel units."""
    prefix=(r'For the three months ended (?P<month>[A-Z][a-z]+) (?P<day>\d{1,2}), '
            r'(?P<year1>(?:19|20)\d{2}) and (?P<year2>(?:19|20)\d{2}), ')
    value=r'\$?\d[\d,]*(?:\.\d+)?'
    bodies=[(r'we repurchased (?P<shares1>'+value+r') million shares and (?P<shares2>'+value+r') million shares '
             r'of our common stock for (?P<cash1>'+value+r') billion and (?P<cash2>'+value+r') billion, '
             r'respectively, through our share repurchase program\.'),
            (r'our Board of Directors declared dividends totaling (?P<dividend1>'+value+r') billion and '
             r'(?P<dividend2>'+value+r') billion, respectively\.')]
    for body in bodies:
        yield from re.finditer(prefix+body,text)
