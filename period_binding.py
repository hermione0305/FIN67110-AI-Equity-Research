"""Per-number periods from original filing columns or explicit text, never run FY.

Unknown formats return unresolved evidence. Column offsets disambiguate repeated
values; year-only columns require an explicit fiscal-calendar mapping in the text.
"""
from datetime import datetime,timedelta
from decimal import Decimal
import re
from quote_matching import paired_year_sentences,paired_quarter_sentences

TOKEN=re.compile(r'(?<!\w)[-−]?\$?\d[\d,]*(?:\.\d+)?%?')
DATE=re.compile(r'\b(?:[A-Z][a-z]+\.?\s+\d{1,2}\s*,\s+\d{4}|\d{4}-\d{2}-\d{2})\b')
YEAR=re.compile(r'\b(?:19|20)\d{2}\b')
WORDS={'three':3,'six':6,'nine':9,'twelve':12,'thirteen':13,'fourteen':14,'sixteen':16,'seventeen':17}
DURATION=re.compile(r'\b(\d+|'+ '|'.join(WORDS)+r')[\s-]+(weeks?|months?)(?:\s+ended)?\b',re.I)
MONEY_COUNT = r'(?P<{side}_amount>\$\d[\d,]*(?:\.\d+)?)\s+(?:million|billion)\s+\((?P<{side}_count>\d[\d,]*)\s+[a-z]+\)'
FISCAL_CHANGE = re.compile(
    r'\bfiscal(?: year)? (?P<later>(?:19|20)\d{2}) compared (?:to|with) fiscal(?: year)? (?P<earlier>(?:19|20)\d{2}),\s+from '
    + MONEY_COUNT.format(side='earlier') + r'\s+to ' + MONEY_COUNT.format(side='later'), re.I)


def amount(text):
    text=text.strip().replace(',','').replace('$','').replace('%','').replace('−','-')
    return Decimal(text)


def token_amount(match,text):
    value=amount(match[0])
    if text[:match.start()].rstrip().endswith('(') and text[match.end():].lstrip().startswith(')'):
        return -abs(value)
    return value


def date_value(text):
    text=re.sub(r'\s+,',',',text)
    text=re.sub(r'^Sept\.?\s','Sep ',text)
    text=re.sub(r'^([A-Za-z]+)\.\s',r'\1 ',text)
    for fmt in ('%B %d, %Y','%b %d, %Y','%Y-%m-%d'):
        try:return datetime.strptime(text,fmt).date()
        except ValueError:pass
    raise ValueError('Unrecognized date')


def split_date_header(heading, years):
    """Combine adjacent duration/month-day and year rows in a printed table."""
    groups=[cell.strip() for cell in heading.split('|') if cell.strip()]
    labels=[cell.strip() for cell in years.split('|') if cell.strip()]
    if not groups or '|' not in heading or '|' not in years or not labels or not all(YEAR.fullmatch(label) for label in labels):
        return []
    dates=[re.fullmatch(r'(?:Years?|(?:[A-Za-z-]+|\d+)\s+(?:Months?|Weeks?))\s+Ended\s+([A-Za-z]+\.?\s+\d{1,2})\s*,?', cell, re.I)
           for cell in groups]
    if not all(dates) or len(labels)%len(groups):
        return []
    width=len(labels)//len(groups)
    if width<2 or any(len(set(labels[i:i+width]))!=width for i in range(0,len(labels),width)):
        return []
    return [f'{dates[i//width][1]}, {year}' for i,year in enumerate(labels)]


def unresolved(reason,method='unknown'):
    return {'status':'unresolved','method':method,'reason':reason,'period_start':None,'period_end':None}


def period(end,n=None,unit=None):
    return {'period_end':end.isoformat(),
            'period_start':(end-timedelta(days=n*7-1)).isoformat() if unit=='week' else None,
            'duration':f'{n} {unit}s' if n else None}


def compact_offsets(text):
    """Presentation matching with original character offsets for numeric tokens."""
    chars=[];positions=[]
    for match in re.finditer(r'\s+|\S',text):
        part=match[0]
        if part.isspace():
            if match.start()>0 and match.end()<len(text) and text[match.start()-1].isdigit() and text[match.end()].isdigit():
                chars.append('\u241f');positions.append(match.start())
            continue
        chars.append(part.translate(str.maketrans({'\u2010':'-','\u2011':'-','\ufe63':'-','\uff0d':'-'})))
        positions.append(match.start())
    return ''.join(chars),positions


def quote_token_span(original,quote,start,end):
    hay,positions=compact_offsets(original);needle,qpos=compact_offsets(quote)
    found=[m.start() for m in re.finditer(re.escape(needle),hay)] if needle else []
    if len(found)!=1:return None
    indexes=[i for i,p in enumerate(qpos) if start<=p<end]
    if not indexes:return None
    return [positions[found[0]+indexes[0]],positions[found[0]+indexes[-1]]+1]


def prose_clause(text,token):
    boundaries=list(re.finditer(r';|\.(?=\s+[A-Z])|\b(?:and|compared\s+(?:to|with)|versus|vs)\b\.?',text,re.I))
    left=max([m.end() for m in boundaries if m.end()<=token.start()]+[0])
    right=min([m.start() for m in boundaries if m.start()>=token.end()]+[len(text)])
    return text[left:right]


class PeriodResolver:
    def __init__(self,texts,*,bind_fiscal_changes=False):
        self.bind_fiscal_changes=bind_fiscal_changes
        self.lines={name:text.splitlines() for name,text in texts.items()}
        self.calendars={}
        for document,lines in self.lines.items():
            mappings={}
            for index,line in enumerate(lines):
                match=re.search(r'References\s+to\s+(.+?)\s+relate\s+to\s+(?:the\s+)?(?:(\d+)[- ]week\s+)?fiscal\s+years?\s+ended\s+(.+?)(?:\.|$)',line,re.I)
                if not match:continue
                labels=YEAR.findall(match[1]);dates=DATE.findall(match[3])
                if len(labels)!=len(dates) or not labels:continue
                try:ends=[date_value(d) for d in dates]
                except ValueError:continue
                for label,end in zip(labels,ends):
                    entry=period(end,int(match[2]) if match[2] else None,'week' if match[2] else None)
                    entry['evidence']=[index+1]
                    mappings.setdefault(label,[]).append(entry)
            for index,line in enumerate(lines):
                for match in re.finditer(r'('+DATE.pattern+r')\s*\(fiscal ((?:19|20)\d{2})\)\s*was a (52|53)-week fiscal period',line,re.I):
                    try:entry=period(date_value(match[1]),int(match[3]),'week')
                    except ValueError:continue
                    entry['evidence']=[index+1];mappings.setdefault(match[2],[]).append(entry)
            for index,line in enumerate(lines):
                for match in re.finditer(r'fiscal (?:[a-z]+ quarter and fiscal year|year) ((?:19|20)\d{2}), which ended ('+DATE.pattern+r')',line,re.I):
                    try:entry=period(date_value(match[2]))
                    except ValueError:continue
                    entry['evidence']=[index+1];mappings.setdefault(match[1],[]).append(entry)
            annual_headers=[]
            for index,line in enumerate(lines):
                cover=re.fullmatch(r'For the fiscal year ended ('+DATE.pattern+r')',line.strip(),re.I) if index<80 and document=='10-K' else None
                if cover:
                    annual_headers.append(([cover[1]], [index+1]))
                if index+1<len(lines) and re.fullmatch(r'\s*\|\s*Years? Ended [^|]+',line,re.I):
                    annual_headers.append((split_date_header(line,lines[index+1]),[index+1,index+2]))
            for dates,evidence in annual_headers:
                for date in dates:
                    try:end=date_value(date)
                    except ValueError:continue
                    prior=mappings.setdefault(str(end.year),[])
                    if prior and any(row['period_end']==end.isoformat() for row in prior):continue
                    prior.append({**period(end),'evidence':evidence})
            self.calendars[document]={year:rows[0] for year,rows in mappings.items()
                if len({(r['period_start'],r['period_end'],r['duration']) for r in rows})==1}

    def line(self,document,line):
        lines=self.lines.get(document,[])
        return lines[line-1] if 1<=line<=len(lines) else ''

    def claim_period(self,document,text,value,span=None,evidence_line=None,source_span=None):
        candidates=[m for m in TOKEN.finditer(text) if token_amount(m,text)==amount(str(value))]
        if span is not None:candidates=[m for m in candidates if list(m.span())==list(span)]
        scoped=prose_clause(text,candidates[0]) if len(candidates)==1 else text
        explicit=bool(DATE.search(scoped) or re.search(r'\b(?:FY|fiscal(?:\s+year)?|in|during|ended)\s+(?:19|20)\d{2}\b',scoped,re.I))
        try:
            result=(self.text_period(document,1,candidates[0],text=text) if len(candidates)==1 else
                    unresolved('Claim has no unique numerical occurrence.','text'))
        except ValueError:result=unresolved('Claim contains an invalid period date.','text')
        if evidence_line is not None:
            labels=re.findall(r'\b(first|second|third|fourth) quarter of fiscal year ((?:19|20)\d{2})\b',text,re.I)
            if labels:
                explicit=True
                binding=self.bind(document,evidence_line,value,span=source_span)
                if binding.get('method')=='quarter highlights heading' and binding['status']=='resolved':
                    result=unresolved('Explicit quarter label does not uniquely match the original heading.','text')
                    unique={(q.lower(),y) for q,y in labels}
                    if len(unique)==1:
                        q,y=next(iter(unique))
                        if q==binding['fiscal_quarter'] and y in (binding['fiscal_year'],binding['prior_fiscal_year']):
                            end=binding['period_end'] if y==binding['fiscal_year'] else binding['comparison_period_end']
                            result={'status':'resolved','method':'explicit quarter matched to original heading',
                                'period_end':end,'period_start':None,'duration':'3 months'}
        return {**result,'explicit_period':explicit}

    def bind(self,document,line,value,span=None,column=None):
        text=self.line(document,line)
        if not text:return unresolved('Original cited line is unavailable.')
        value=amount(str(value))
        tokens=[m for m in TOKEN.finditer(text) if token_amount(m,text)==value]
        if span is not None:
            tokens=[m for m in tokens if list(m.span())==list(span)]
            if len(tokens)!=1:return unresolved('Numeric offset does not identify the stated original value.')
        cells=[]
        for cell in re.finditer(r'(?:^|\|)([^|]*)',text):
            if cell.start(1)==0:continue # The field before the first delimiter is the row label.
            body=cell[1].strip()
            if re.fullmatch(r'\(?[-−]?\$?\s*\d[\d,]*(?:\.\d+)?\s*%?\)?',body):
                match=TOKEN.search(cell[1])
                if match:cells.append((cell.start(1)+match.start(),cell.start(1)+match.end()))
        if cells:
            matches=[i for i,s in enumerate(cells) if any(list(m.span())==list(s) for m in tokens)]
            if column is not None:matches=[i for i in matches if i==column]
            if len(matches)!=1:return unresolved('Value occurs in more than one table column or disagrees with its column.','table')
            try:return self.table_period(document,line,len(cells),matches[0],cells[matches[0]])
            except ValueError:return unresolved('Original period heading contains an invalid date.','table')
        if len(tokens)!=1:return unresolved('No unique original occurrence establishes a prose period.','text')
        try:return self.text_period(document,line,tokens[0])
        except ValueError:return unresolved('Original prose contains an invalid period date.','text')

    def split_quarter_sales_period(self, document, line, count, column, span):
        """Bind dollar and supported change cells in the split quarter/YTD sales layout."""
        if count != 8:
            return None
        lines = self.lines[document]

        def cells(row):
            return [cell.strip() for cell in row.replace('\u200b', '').split('|') if cell.strip()]

        for index in range(line - 2, max(1, line - 12), -1):
            labels = cells(lines[index])
            if not any(re.fullmatch(r'Change \(\d+\)', label, re.I) for label in labels):
                # Skip only blank or data rows between the header and the quote.
                if labels and (len(labels) < 2 or '%' not in labels or not any(TOKEN.fullmatch(cell) for cell in labels[1:])):
                    return None
                continue
            headings = cells(lines[index - 2])
            if [h.casefold() for h in headings] != ['second quarter ended', 'two quarters ended']:
                return None
            dates = cells(lines[index - 1])
            if (len(labels) != 8 or len(dates) != 8
                    or any(not YEAR.fullmatch(labels[i]) for i in (0, 2, 4, 6))
                    or any(labels[i + 1].casefold() != f'change ({i // 2 + 1})'
                           or dates[i + 1].casefold() != 'percentage' for i in (0, 2, 4, 6))):
                return unresolved('Split sales table has incomplete or conflicting period columns.', 'table')
            if cells(lines[index - 3]) and cells(lines[index - 3])[0].casefold() != '($ in millions)':
                return unresolved('Split sales table has no governing dollar scale.', 'table')
            scale = next((i for i in range(index - 3, max(-1, index - 7), -1)
                          if cells(lines[i])), None)
            if scale is None or cells(lines[scale]) != ['($ in millions)']:
                return unresolved('Split sales table has no governing dollar scale.', 'table')
            if any(not re.fullmatch(r'[A-Za-z]+\.?\s+\d{1,2},', dates[i]) for i in (0, 2, 4, 6)):
                return unresolved('Split sales table has an incomplete end date.', 'table')
            ends = [date_value(f'{dates[i]} {labels[i]}') for i in (0, 2, 4, 6)]
            if ends[:2] != ends[2:] or not 350 <= (ends[0] - ends[1]).days <= 380:
                return unresolved('Quarter and year-to-date columns disagree on their fiscal end dates.', 'table')
            row_cells = cells(lines[line - 1])[1:]
            if len(row_cells) != 16 or any(row_cells[i:i + 1] != ['$']
                    or row_cells[i + 3] != '%' for i in (0, 4, 8, 12)):
                return unresolved('Split sales table row does not match the amount and change headings.', 'table')
            scope = 'quarter' if column < 4 else 'year to date'
            result = {'status': 'resolved', 'method': 'table', **period(ends[column // 2]),
                      'duration': scope, 'column_label': scope, 'unit': 'USD millions',
                      'column': column, 'number_span': list(span),
                      'evidence': [scale + 1, index - 1, index, index + 1]}
            if column % 2:
                if column in (3, 7):
                    return unresolved('The prior-year change has no dated comparison column.', 'table')
                footnote = f'({column // 2 + 1})'
                period_label = 'second quarter' if column == 1 else 'first two quarters'
                current, prior = ends[column // 2:column // 2 + 2]
                expected = (f'This column represents the percentage change in the {period_label} of '
                            f'{current.year}, compared to the {period_label} of {prior.year}.')
                matching = []
                for note_index in range(line, min(len(lines), line + 12)):
                    note = cells(lines[note_index])
                    if not note or ('%' in note and len(note) > 2 and not note[0].startswith('(')):
                        continue
                    if not re.fullmatch(r'\(\d+\)', note[0]):
                        break
                    if note[0] == footnote:
                        matching.append((note_index + 1, note[1:]))
                if len(matching) != 1 or matching[0][1] != [expected]:
                    return unresolved('The sales change footnote is missing or conflicts with its dated columns.', 'table')
                result.update(column_label='change', unit='percent', comparison_period_end=prior.isoformat())
                result['evidence'].append(matching[0][0])
            return result
        return None

    def table_period(self,document,line,count,column,span):
        split = self.split_quarter_sales_period(document, line, count, column, span)
        if split is not None:
            return split
        lines=self.lines[document];header=None;column_labels=[];label_evidence=[]
        # Many earnings releases state an exact period in prose immediately
        # above a two-column 2026/2025 highlights table. Bind the data column
        # to that dated heading instead of requiring dates inside the table.
        if count == 2:
            for index in range(line-2,max(-1,line-12),-1):
                heading_text=lines[index]
                dates=DATE.findall(heading_text)
                if len(dates)==1:
                    first=dates[0]
                    match=re.search(r'\b'+re.escape(first)+r'\s+and\s+((?:19|20)\d{2})\b',heading_text,re.I)
                    if match:
                        parsed=date_value(first)
                        dates=[first,f'{parsed.strftime("%B")} {parsed.day}, {match[1]}']
                if len(dates)!=2 or not re.search(
                    r'\b(?:financial highlights|three months ended|six months ended|nine months ended|twelve months ended)',
                    heading_text,re.I):
                    continue
                year_row=None
                for row_index in range(index+1,min(line-1,index+4)):
                    labels=[c.strip() for c in lines[row_index].split('|') if c.strip()]
                    if len(labels)==2 and all(YEAR.fullmatch(c) for c in labels):
                        year_row=(row_index,labels);break
                if year_row is None:
                    continue
                ends=[date_value(d) for d in dates]
                labels=year_row[1]
                if [e.year for e in ends]!=[int(y) for y in labels]:
                    continue
                duration_match=re.search(r'\b(three|six|nine|twelve) months ended\b',heading_text,re.I)
                duration={'three':3,'six':6,'nine':9,'twelve':12}.get(duration_match[1].lower()) if duration_match else None
                result={'status':'resolved','method':'dated highlights heading',**period(ends[column]),
                        'duration':f'{duration} months' if duration else None,'column':column,
                        'column_label':'current' if column==0 else 'prior',
                        'evidence':[index+1,year_row[0]+1]}
                return result
        # A common SEC exhibit format has separate quarter and annual period
        # groups above four year columns. Map each year label to its group.
        if count == 4:
            for index in range(line-2,max(-1,line-12),-1):
                heading_text=lines[index]
                dates=DATE.findall(heading_text)
                years_row=None
                for row_index in range(index+1,min(line-1,index+4)):
                    labels=[c.strip() for c in lines[row_index].split('|') if c.strip()]
                    if len(labels)==4 and all(YEAR.fullmatch(c) for c in labels):
                        years_row=(row_index,labels);break
                if len(dates)!=1 or years_row is None or not re.search(
                    r'\bThree Months Ended\b.*\bYear Ended\b',heading_text,re.I):
                    continue
                end_month_day=dates[0]
                quarter_year,quarter_prior,annual_year,annual_prior=map(int,years_row[1])
                if quarter_year!=annual_year or quarter_prior!=annual_prior:
                    continue
                ends=[date_value(f'{end_month_day} {year}') for year in years_row[1]]
                is_quarter=column<2
                result={'status':'resolved','method':'grouped quarter and annual table heading',
                        **period(ends[column]),'duration':'3 months' if is_quarter else '12 months',
                        'column':column,'column_label':'current' if column%2==0 else 'prior',
                        'evidence':[index+1,years_row[0]+1]}
                return result
        for index in range(line-2,max(-1,line-82),-1):
            text=lines[index]
            if '|' not in text:continue
            cells=[c.strip() for c in text.split('|') if c.strip()]
            if any(re.fullmatch(r'(?:current|prior|previous|comparative|latest)(?:\s+(?:year|period|quarter))?',c,re.I) for c in cells):
                return unresolved('Relative period labels do not establish absolute dates.','table')
            # Comparative columns report change against the explicit prior date
            # in their own duration group, including quarter and YTD tables.
            if (len(cells)==count and count%3==0 and
                all(DATE.fullmatch(cells[i]) and DATE.fullmatch(cells[i+1])
                    and cells[i+2].casefold()=='change'
                    and date_value(cells[i])>date_value(cells[i+1]) for i in range(0,count,3))):
                column_labels=['current','prior','change']*(count//3)
                dates=[cells[i-2] if label=='change' else cells[i] for i,label in enumerate(column_labels)]
                header=(index,dates,True);break
            full=[DATE.fullmatch(c) for c in cells]
            years=[YEAR.fullmatch(c) for c in cells]
            if cells and (all(full) or all(years)):
                # A closer heading with a different shape blocks use of an older table.
                if len(cells)!=count:
                    labels=[c.strip().lower().replace('*','') for c in lines[index+1].split('|') if c.strip()] if index+1<line-1 else []
                    if all(full) and len(cells)==2 and count==5 and labels==['revenue','% of revenue','y/y %','revenue','% of revenue']:
                        cells=[cells[0]]*3+[cells[1]]*2;column_labels=labels;label_evidence=[index+2]
                    else:return unresolved('Period heading does not match the number of data columns.','table')
                header=(index,cells,all(full));break
        if header is None:return unresolved('No explicit matching period heading was found.','table')
        index,cells,full=header
        if not full and index>0 and (dates:=split_date_header(lines[index-1],lines[index])):
            cells,full=dates,True
            label_evidence.append(index)
        for earlier in range(index-1,max(-1,index-5),-1):
            prior=lines[earlier]
            if not prior.strip() or not prior.replace('|','').strip():continue
            previous=[c.strip() for c in prior.split('|') if c.strip()]
            prior_dates=bool(previous) and all(DATE.fullmatch(c) for c in previous)
            prior_years=bool(previous) and all(YEAR.fullmatch(c) for c in previous)
            if not (prior_dates or prior_years):break
            if len(previous)!=count:return unresolved('Adjacent period headings disagree on column count.','table')
            if full==prior_dates and cells!=previous:
                return unresolved('Adjacent period headings give conflicting periods.','table')
            if full and prior_years:
                for date,label in zip(cells,previous):
                    known=self.calendars[document].get(label)
                    if known and known['period_end']!=date_value(date).isoformat():
                        return unresolved('Date columns conflict with the stated fiscal calendar.','table')
        evidence=[index+1]+label_evidence
        if not full:
            entry=self.calendars[document].get(cells[column])
            if not entry:return unresolved('Year column has no unambiguous explicit fiscal-end mapping.','table')
            result={k:v for k,v in entry.items() if k!='evidence'};evidence+=entry['evidence']
            # A fiscal-end mapping cannot silently turn a quarter's year label
            # into the annual end date. Require agreement with stated durations.
            for j in range(index-1,max(-1,index-9),-1):
                found=list(DURATION.finditer(lines[j]))
                if found:
                    spans=[(int(m[1]) if m[1].isdigit() else WORDS[m[1].lower()],m[2].lower().rstrip('s')) for m in found]
                    if len(spans)==1:n,unit=spans[0]
                    elif len(spans)==count:n,unit=spans[column]
                    elif count==2*len(spans) and all(cells[i:i+2]==cells[:2] for i in range(0,count,2)):
                        n,unit=spans[column//2]
                    else:return unresolved('Year columns cannot be mapped to stated durations.','table')
                    if result['duration']!=f'{n} {unit}s':
                        return unresolved('A subannual year column has no explicit end date.','table')
                    evidence.append(j+1);break
                if re.search(r'quarters?\s+ended',lines[j],re.I):
                    return unresolved('Quarter year column has no explicit end date.','table')
                if re.search(r'years?\s+ended',lines[j],re.I):break
        else:
            dates=[date_value(c) for c in cells]
            durations=[];duration_line=None
            for j in range(index-1,max(-1,index-9),-1):
                found=list(DURATION.finditer(lines[j]))
                if found:
                    groups=[(m.start(),int(m[1]) if m[1].isdigit() else WORDS[m[1].lower()],
                             m[2].lower().rstrip('s')) for m in found]
                    groups.extend((m.start(),12,'month') for m in re.finditer(r'\byear\s+ended\b',lines[j],re.I))
                    durations=[(length,unit) for _,length,unit in sorted(groups)]
                    duration_line=j+1;break
                if re.search(r'years?\s+ended',lines[j],re.I):break
            n=unit=None
            if len(durations)==1:n,unit=durations[0]
            elif len(durations)==count:n,unit=durations[column]
            elif column_labels and column_labels[column] in ('current','prior','change') and count==3*len(durations):
                n,unit=durations[column//3]
            elif len(durations)>1 and count==2*len(durations) and all(dates[i:i+2]==dates[:2] for i in range(0,count,2)):
                n,unit=durations[column//2]
            elif durations or len(set(dates))!=len(dates):
                return unresolved('Repeated/mixed date columns lack an unambiguous duration mapping.','table')
            result=period(dates[column],n,unit)
            if duration_line:evidence.append(duration_line)
        if column_labels:
            result['column_label']=column_labels[column]
            if '%' in column_labels[column]:result['unit']='percent'
            if column_labels[column]=='y/y %':result['comparison_period_end']=date_value(cells[-1]).isoformat()
            if column_labels[column]=='change':result['comparison_period_end']=date_value(cells[column-1]).isoformat()
        row=lines[line-1]
        if row[span[0]:span[1]].endswith('%') or re.match(r'\s*%|\s*\|\s*%\s*(?:\||$)',row[span[1]:]):
            result['unit']='percent'
        elif 'unit' not in result and column_labels and column_labels[column]=='change':
            return unresolved('Change column has no explicit percentage unit.','table')
        elif 'unit' not in result:
            # Require the immediate table introduction, optionally separated by
            # duration and empty table rows, to establish the amount scale.
            for j in range(index-1,max(-1,index-6),-1):
                heading=lines[j].strip()
                if not heading.strip('| ') or DURATION.search(heading) and heading.startswith('|'):continue
                if re.search(r'\(dollars in millions\)\s*:\s*$',heading,re.I):
                    result['unit']='USD millions';evidence.append(j+1)
                break
        return {'status':'resolved','method':'table',**result,'column':column,
                'number_span':list(span),'evidence':sorted(set(evidence))}

    def highlights_period(self,document,line,token):
        # A heading governs only its contiguous bullet list. Never search past
        # another section, blank line, or prose paragraph for a convenient FY.
        lines=self.lines.get(document,[])
        if not self.line(document,line).lstrip().startswith('•'):return None
        for index in range(line-2,-1,-1):
            prior=lines[index]
            if prior.lstrip().startswith('•'):continue
            heading=re.fullmatch(r'Highlights for ((?:19|20)\d{2}) include:',prior.strip())
            if not heading:return None
            entry=self.calendars.get(document,{}).get(heading[1])
            if not entry:return unresolved('Highlights fiscal year lacks an explicit calendar.','highlights heading')
            return {'status':'resolved','method':'highlights heading',
                **{k:v for k,v in entry.items() if k!='evidence'},
                'number_span':list(token.span()),'evidence':sorted(set([line,index+1]+entry['evidence']))}
        return None

    def release_highlights_period(self, document, line, token):
        """Bind a number in a quarter-highlight bullet to the release table's dated quarter columns.

        This is deliberately limited to bullets under an explicit FY fourth-quarter
        heading, and maps values only when they fall on one side of a literal
        ``compared to`` pair. Repurchase totals and other unpaired values remain
        unresolved rather than inheriting a nearby period.
        """
        if document != 'earnings_release_99_1':
            return None
        lines = self.lines[document]
        text = lines[line - 1]
        if not text.startswith(('• ', '◦ ')):
            return None
        header_index = line - 2
        while header_index >= 0 and lines[header_index].startswith(('• ', '◦ ')):
            header_index -= 1
        if header_index < 0 or not re.fullmatch(
                r"FY (\d{4})['’]s Fourth Quarter Financial Highlights \(Compared to FY (\d{4})['’]s Fourth Quarter\):",
                lines[header_index], re.I):
            return None
        current_year, prior_year = map(int, re.findall(r'FY (\d{4})', lines[header_index], re.I))
        if current_year - prior_year != 1:
            return None

        # Require the quarter's dated four-column statement header as the
        # authoritative mapping, rather than treating the release date as a
        # reporting period.
        table = None
        for index, row in enumerate(lines):
            if not re.search(r'Three Months Ended', row, re.I):
                continue
            year_row = lines[index + 1] if index + 1 < len(lines) else ''
            years = [int(x) for x in re.findall(r'(?<!\d)(?:19|20)\d{2}(?!\d)', year_row)]
            month_day = re.search(r'Three Months Ended\s+([A-Za-z]+\.?\s+\d{1,2})\s*,', row, re.I)
            if month_day and len(years) == 4 and years == [current_year, prior_year, current_year, prior_year]:
                table = (index + 1, date_value(f'{month_day[1]}, {current_year}'),
                         date_value(f'{month_day[1]}, {prior_year}'))
                break
        if table is None:
            return None
        table_line, current_end, prior_end = table

        # Split semicolon-separated sub-comparisons, then identify the value
        # immediately before/after each comparison. Ignore a fiscal-year label
        # such as FY 2025 while extracting the prior-side value.
        cursor = 0
        for clause in text.split(';'):
            compared = list(re.finditer(r'\bcompared to\b', clause, re.I))
            for match in compared:
                left = clause[:match.start()]
                right = clause[match.end():]
                left_tokens = [m for m in TOKEN.finditer(left)]
                right_cut = re.search(r'\bFY\s+(?:19|20)\d{2}\b', right, re.I)
                right_value_text = right[:right_cut.start()] if right_cut else right
                right_tokens = [m for m in TOKEN.finditer(right_value_text)]
                local_start = token.start() - cursor
                local_end = token.end() - cursor
                if 0 <= local_start < len(left):
                    candidates = left_tokens
                    fiscal_year_side = current_end
                elif local_start >= match.end() and (not right_cut or local_start < match.end() + right_cut.start()):
                    candidates = right_tokens
                    fiscal_year_side = prior_end
                else:
                    continue
                candidate_spans = ([ (m.start(), m.end()) for m in left_tokens ] if local_start < len(left)
                                   else [ (match.end() + m.start(), match.end() + m.end()) for m in right_tokens ])
                if (local_start, local_end) not in candidate_spans:
                    continue
                token_text = token.group()
                nearby=text[max(0,token.start()-45):min(len(text),token.end()+45)]
                if '%' in token_text:
                    unit = 'percent'
                elif '$' in token_text and re.search(r'\b(?:per diluted|diluted earnings|earnings per)\b.*\bshare\b|\bper diluted share\b', nearby, re.I):
                    unit = 'USD/share'
                elif '$' in token_text:
                    unit_match = re.search(r'\b(million|billion)\b', clause, re.I)
                    unit = 'USD ' + (unit_match[1].lower() if unit_match else 'as stated')
                elif re.search(r'\bhomes?\b', clause, re.I):
                    unit = 'homes'
                else:
                    unit = 'units as stated'
                return {'status': 'resolved', 'method': 'dated earnings-release quarter highlights',
                        **period(fiscal_year_side, 3, 'month'), 'unit': unit,
                        'comparison_period_end': prior_end.isoformat(),
                        'number_span': list(token.span()),
                        'evidence': [line, header_index + 1, table_line, table_line + 1]}
            cursor += len(clause) + 1
        # A standalone repurchase bullet belongs to the explicitly headed Q4
        # highlights section only when it occurs before the full-year heading.
        # The heading and the release statement table jointly establish its
        # scope; a similar value elsewhere in the release stays unresolved.
        if re.search(r'\brepurchased\b.*\bshares\b', text, re.I):
            unit = None
            nearby=text[max(0,token.start()-45):min(len(text),token.end()+45)]
            before=text[max(0,token.start()-45):token.start()]
            if re.search(r'average price of\s*$', before, re.I): unit='USD/share'
            elif re.search(r'total purchase price of\s*$', before, re.I):
                scale=re.search(r'\b(million|billion)\b',text,re.I)
                unit='USD '+(scale[1].lower() if scale else 'as stated')
            elif re.search(r'\bmillion shares\b', nearby, re.I): unit='million shares'
            elif '$' in token.group():
                scale=re.search(r'\b(million|billion)\b',text,re.I)
                unit='USD '+(scale[1].lower() if scale else 'as stated')
            else: unit='shares as stated'
            return {'status':'resolved','method':'dated earnings-release quarter highlights',
                    **period(current_end,3,'month'),'unit':unit,
                    'comparison_period_end':prior_end.isoformat(),
                    'number_span':list(token.span()),
                    'evidence':[line,header_index+1,table_line,table_line+1]}
        return None

    def quarter_highlights_period(self,document,line,token):
        lines=self.lines.get(document,[])
        current=self.line(document,line)
        label=bool(re.fullmatch(r'Highlights from the (first|second|third|fourth) quarter of fiscal year ((?:19|20)\d{2}) compared with the (first|second|third|fourth) quarter of fiscal year ((?:19|20)\d{2}) included:',current,re.I))
        if not (label or current.lstrip().startswith('•') or (line>=2 and lines[line-2].strip()=='•')):return None
        # Product identifiers do not acquire a financial meaning from a heading.
        if not (label or token[0].startswith('$') or token[0].endswith('%') or re.match(r'\s*(?:%|billion\b|million\b|thousand\b)',current[token.end():],re.I)):
            return None
        index=line-1 if label else line-2;heading=None
        pattern=(r'Highlights from the (first|second|third|fourth) quarter of fiscal year ((?:19|20)\d{2}) '
                 r'compared with the (first|second|third|fourth) quarter of fiscal year ((?:19|20)\d{2}) included:')
        while index>=0:
            row=lines[index].strip()
            match=re.fullmatch(pattern,row,re.I)
            if match:heading=(index,match);break
            if row=='•' or row.startswith('• '):index-=1;continue
            if index>0 and lines[index-1].strip()=='•':index-=2;continue
            return None
        if not heading:return None
        index,match=heading
        if match[1].lower()!=match[3].lower() or int(match[2])-int(match[4])!=1:
            return unresolved('Quarter highlights heading does not establish comparable fiscal quarters.','quarter highlights heading')
        covers=[];pairs={}
        for i,row in enumerate(lines):
            cover=re.search(r'For the Quarterly Period Ended ('+DATE.pattern+r')',row,re.I)
            if cover:covers.append((date_value(cover[1]),i+1))
            table=re.match(r'^Three Months Ended ([A-Za-z]+\s+\d{1,2}),\s*\|',row,re.I)
            if table:
                years=YEAR.findall(row[table.end():])
                if len(years)!=2:continue
                ends=tuple(date_value(table[1]+', '+year) for year in years)
                pairs.setdefault(ends,[]).append(i+1)
        if len({d for d,_ in covers})!=1:return unresolved('Quarter cover date is missing or conflicting.','quarter highlights heading')
        end=covers[0][0]
        matching=[(ends,where) for ends,where in pairs.items() if ends[0]==end and 350<=(ends[0]-ends[1]).days<=380]
        if len(matching)!=1:return unresolved('No unique three-month comparison table matches the quarter cover.','quarter highlights heading')
        ends,where=matching[0]
        unit=None
        if token[0].endswith('%') or re.match(r'\s*%',current[token.end():]):unit='percent'
        elif token[0].startswith('$'):
            scale=re.match(r'\s*(billion|million|thousand)\b',current[token.end():],re.I)
            if scale:unit='USD '+scale[1].lower()
        if label:
            years=list(YEAR.finditer(current))
            if token.span() not in [m.span() for m in years]:return None
            end=ends[[m.span() for m in years].index(token.span())]
        return {'status':'resolved','method':'quarter highlights heading',**period(end),
            'duration':'3 months','fiscal_quarter':match[1].lower(),'fiscal_year':match[2],'prior_fiscal_year':match[4],
            'comparison_period_end':ends[1].isoformat(),**({'unit':unit} if unit else {}),'number_span':list(token.span()),
            'evidence':sorted(set([line,index+1,covers[0][1],where[0]]))}

    def narrative_event_date(self,document,line,token,text=None):
        text=self.line(document,line) if text is None else text
        patterns=[(r'\b(?:originally )?established in (?P<year>(?:19|20)\d{2})\b','year'),
                  (r'\bincorporated in [A-Za-z][A-Za-z ]{0,60} in (?P<year>(?:19|20)\d{2})\b','year'),
                  (r'\bIn (?P<month>January|February|March|April|May|June|July|August|September|October|November|December) (?P<year>(?:19|20)\d{2}), we announced\b','month')]
        for pattern,precision in patterns:
            for match in re.finditer(pattern,text):
                if token.start()!=match.start('year') or token[0].rstrip(',')!=match['year']:continue
                value=match['year']
                if precision=='month':value+='-'+datetime.strptime(match['month'],'%B').strftime('%m')
                return {'status':'resolved','method':'narrative event date','period_start':None,'period_end':None,
                    'event_date':value,'date_precision':precision,'number_span':list(token.span()),'evidence':[line]}
        return None

    def quarter_comparison_heading(self,document,line,token):
        if line<2:return None
        heading=self.line(document,line-1)
        match=re.fullmatch(r'Three Months Ended ('+DATE.pattern+r') Compared with Three Months Ended ('+DATE.pattern+r')',heading)
        if not match:return None
        end,prior=map(date_value,match.groups())
        if not 350<=(end-prior).days<=380:return unresolved('Comparison dates are not comparable quarters.','quarter comparison heading')
        return {'status':'resolved','method':'quarter comparison heading',**period(end),'duration':'3 months',
            'comparison_period_end':prior.isoformat(),'number_span':list(token.span()),'evidence':[line-1,line]}

    def release_quarter_comparison(self, document, line, token):
        """Resolve a paired metric in a dated earnings-release highlights block."""
        if document != 'earnings_release_99_1':
            return None
        lines = self.lines[document]
        text = lines[line - 1]
        if not text.startswith(('• ', '◦ ')):
            return None
        comparison = list(re.finditer(r'\bcompared (?:to|with)\b', text, re.I))
        if len(comparison) != 1 or ';' in text:
            return None
        cut = comparison[0]
        metrics = r'(?P<metric>\$\d[\d,]*(?:\.\d+)?\s+(?:million|billion)|\d+(?:\.\d+)?%)'
        left = list(re.finditer(metrics, text[:cut.start()], re.I))
        right = list(re.finditer(metrics, text[cut.end():], re.I))
        if len(left) != 1 or len(right) != 1:
            return None
        spans = [left[0].start(), cut.end() + right[0].start()]
        if token.start() not in spans:
            return None
        scale = lambda match: match[0].split()[-1].lower() if match[0].startswith('$') else 'percent'
        if scale(left[0]) != scale(right[0]):
            return None
        index = line - 2
        while index >= 0 and lines[index].startswith(('• ', '◦ ')):
            index -= 1
        quarter = r'(first|second|third|fourth)'
        header = re.fullmatch(r"FY (\d{4})['’]s " + quarter + r" Quarter Financial Highlights "
                              + r"\(Compared to FY (\d{4})['’]s " + quarter + r" Quarter\):",
                              lines[index], re.I) if index >= 0 else None
        if not header or header[2].lower() != header[4].lower() or int(header[1]) - int(header[3]) != 1:
            return None
        prior = re.findall(r"FY (\d{4})['’]s " + quarter + r" quarter", text[cut.end():], re.I)
        if prior != [(header[3], header[4].lower())] or YEAR.search(text[:cut.start()]):
            return None

        dates = {}
        pattern = (r'Financial Highlights for the three months ended '
                   r'([A-Za-z]+\s+\d{1,2}),\s*(\d{4}) and (\d{4})(?: \(unaudited\))?:')
        for i, row in enumerate(lines, 1):
            dated = re.fullmatch(pattern, row, re.I)
            if dated and (dated[2], dated[3]) == (header[1], header[3]):
                ends = (date_value(f'{dated[1]}, {dated[2]}'), date_value(f'{dated[1]}, {dated[3]}'))
                dates.setdefault(ends, i)
        if len(dates) != 1:
            return None
        ends, date_line = next(iter(dates.items()))
        covers = []
        for i, row in enumerate(lines[:index], 1):
            for match in re.finditer(r'\b' + re.escape(header[2]) + r' quarter ended (' + DATE.pattern + r')', row, re.I):
                covers.append((date_value(match[1]), i))
        if not covers or {date for date, _ in covers} != {ends[0]}:
            return None

        unit = scale(left[0])
        return {'status': 'resolved', 'method': 'release quarter comparison',
                **period(ends[spans.index(token.start())], 3, 'month'),
                'unit': unit if unit == 'percent' else 'USD ' + unit,
                'number_span': list(token.span()),
                'evidence': sorted({line, index + 1, date_line, covers[0][1]})}

    def text_period(self,document,line,token,text=None):
        original_text=text is None
        text=self.line(document,line) if text is None else text
        if original_text:
            release_period = self.release_highlights_period(document, line, token)
            if release_period is not None:
                return release_period
            release_period = self.release_quarter_comparison(document, line, token)
            if release_period is not None:
                return release_period
        event=self.narrative_event_date(document,line,token,text=text)
        if event is not None:return event
        if self.bind_fiscal_changes:
            for match in FISCAL_CHANGE.finditer(text):
                for side in ('earlier','later'):
                    if token.span() not in (match.span(side+'_amount'),match.span(side+'_count')):
                        continue
                    entry=self.calendars[document].get(match[side])
                    if int(match['later'])!=int(match['earlier'])+1 or not entry:
                        return unresolved('Fiscal comparison lacks consecutive years or an explicit calendar.','ordered fiscal comparison')
                    return {'status':'resolved','method':'ordered fiscal comparison',
                            **{key:value for key,value in entry.items() if key!='evidence'},
                            'number_span':list(token.span()),'evidence':sorted(set([line]+entry['evidence']))}
        if original_text and text.startswith('Highlights from the '):
            label=self.quarter_highlights_period(document,line,token)
            if label is not None and label['status']=='resolved':return label
        for paired in paired_quarter_sentences(text):
            for name in ('shares','cash','dividend'):
                for index in (1,2):
                    key=name+str(index)
                    if key not in paired.groupdict() or token.span()!=paired.span(key):continue
                    end=date_value(paired['month']+' '+paired['day']+', '+paired['year'+str(index)])
                    return {'status':'resolved','method':'paired quarter periods',**period(end),'duration':'3 months',
                        'unit':'million shares' if name=='shares' else 'USD billion',
                        'number_span':list(token.span()),'evidence':[line]}
        for paired in paired_year_sentences(text):
            for name in ('shares','price','total'):
                for index in (1,2):
                    if token.span()!=paired.span(name+str(index)):continue
                    entry=self.calendars.get(document,{}).get(paired['year'+str(index)])
                    if not entry:return unresolved('Paired fiscal year lacks an explicit fiscal calendar.','paired fiscal years')
                    unit={'shares':'shares','price':'USD/share'}.get(name)
                    unit_evidence=[]
                    if name=='total':
                        # Only a governing Item heading may establish the scale;
                        # do not borrow a nearby unrelated table's units.
                        for j in range(line-2,-1,-1):
                            heading=self.lines[document][j]
                            if re.match(r'^Item\s+\d+\b',heading,re.I):
                                if re.search(r'amounts in millions, except per share, share,',heading,re.I):
                                    unit='USD millions';unit_evidence=[j+1]
                                break
                        if not unit:return unresolved('Paired monetary total has no governing unit declaration.','paired fiscal years')
                    return {'status':'resolved','method':'paired fiscal years',
                        **{k:v for k,v in entry.items() if k!='evidence'},'unit':unit,
                        'number_span':list(token.span()),'evidence':sorted(set([line]+entry['evidence']+unit_evidence))}
        # Parallel values may follow their fiscal-year labels ("in FY2025 and
        # FY2024, 54% and 49%, respectively"). Bind by position, not by the
        # nearest year token, which can reverse or lose the second value.
        ordered_percentages=re.compile(
            r'\b(?:in|during)\s+fiscal\s+(?P<year1>(?:19|20)\d{2})\s+and\s+'
            r'(?P<year2>(?:19|20)\d{2})\s*,?\s+(?:approximately\s+)?'
            r'(?P<first>\d+(?:\.\d+)?)\s*%\s+and\s+'
            r'(?P<second>\d+(?:\.\d+)?)\s*%[^.;]*?\brespectively\b',re.I)
        for match in ordered_percentages.finditer(text):
            for name,year in (('first','year1'),('second','year2')):
                if token.start()!=match.start(name):continue
                entry=self.calendars.get(document,{}).get(match[year])
                if not entry:return unresolved('Paired fiscal year lacks an explicit fiscal calendar.','ordered parallel percentages')
                return {'status':'resolved','method':'ordered parallel percentages',**{k:v for k,v in entry.items() if k!='evidence'},
                        'unit':'percent','number_span':list(token.span()),
                        'evidence':sorted(set([line]+entry['evidence']))}
        # Two percentage inputs followed by two explicit fiscal years form an
        # ordered pair. Resolve them before splitting comparison clauses.
        parallel=re.compile(r'(?P<first>\d+(?:\.\d+)?)\s*%\s+and\s+'
            r'(?P<second>\d+(?:\.\d+)?)\s*%\s+of\s+[^.;%]*?'
            r'\b(?:during|in)\s+(?P<year1>(?:19|20)\d{2})\s+and\s+'
            r'(?P<year2>(?:19|20)\d{2})\b',re.I)
        for match in parallel.finditer(text):
            for name,year in (('first','year1'),('second','year2')):
                if token.start()!=match.start(name):continue
                entry=self.calendars.get(document,{}).get(match[year])
                if not entry:return unresolved('Paired fiscal year lacks an explicit fiscal calendar.','parallel percentages')
                return {'status':'resolved','method':'parallel percentages',
                    **{k:v for k,v in entry.items() if k!='evidence'},
                    'number_span':list(token.span()),'evidence':sorted(set([line]+entry['evidence']))}
        dates=list(DATE.finditer(text))
        for match in dates:
            if match.start()<=token.start()<match.end():
                return {'status':'resolved','method':'explicit date reference',**period(date_value(match[0])),
                        'number_span':list(token.span()),'evidence':[line]}
        # Explicit parallel quantities followed by corresponding dates, e.g.
        # warehouse counts at three stated dates. Do not apply to mixed prose.
        if len(dates)>1:
            prefix=text[:dates[0].start()]
            sentence=prefix.rfind('. ')
            start=max(sentence+2 if sentence>=0 else 0,prefix.rfind(';')+1)
            quantities=list(TOKEN.finditer(text,start,dates[0].start()))
            if (len(quantities)==len(dates) and re.search(r'\bat\s*$',prefix,re.I)
                    and any(m.span()==token.span() for m in quantities)):
                position=next(i for i,m in enumerate(quantities) if m.span()==token.span())
                return {'status':'resolved','method':'explicit parallel dates',**period(date_value(dates[position][0])),
                        'number_span':list(token.span()),'evidence':[line]}
        # Keep separately stated comparison clauses separate. More than one
        # fiscal year/date in the applicable clause is ambiguous, not current FY.
        clause=prose_clause(text,token);full=DATE.findall(clause)
        durations=list(DURATION.finditer(clause))
        if len(durations)>1:return unresolved('Applicable prose names multiple durations.','text')
        n=unit=None
        if durations:
            n=int(durations[0][1]) if durations[0][1].isdigit() else WORDS[durations[0][1].lower()]
            unit=durations[0][2].lower().rstrip('s')
        if len(full)==1:result=period(date_value(full[0]),n,unit)
        elif not full:
            years=set(YEAR.findall(clause))
            if not years and original_text and not durations:
                heading=self.highlights_period(document,line,token)
                if heading is not None:return heading
                quarter_heading=self.quarter_highlights_period(document,line,token)
                if quarter_heading is not None:return quarter_heading
                comparison=self.quarter_comparison_heading(document,line,token)
                if comparison is not None:return comparison
            if len(years)!=1:return unresolved('Applicable prose does not establish one explicit period.','text')
            entry=self.calendars[document].get(next(iter(years)))
            if not entry:return unresolved('Explicit prose year lacks a fiscal-end mapping.','text')
            if n is not None and entry['duration']!=f'{n} {unit}s':
                return unresolved('A subannual duration and fiscal year do not establish its end date.','text')
            result={k:v for k,v in entry.items() if k!='evidence'}
            return {'status':'resolved','method':'explicit fiscal year',**result,
                    'number_span':list(token.span()),'evidence':sorted(set([line]+entry['evidence']))}
        else:return unresolved('Applicable prose names multiple dates without a value mapping.','text')
        return {'status':'resolved','method':'explicit date',**result,'number_span':list(token.span()),'evidence':[line]}
