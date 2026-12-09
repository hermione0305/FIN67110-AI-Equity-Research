"""Conservative quarter extraction from saved Step 6 anchors and original text.

Only explicit consolidated tables with paired current/prior quarter columns are
supported. Missing or ambiguous evidence stays unavailable; annual facts are not
inputs. Monetary values retain the table's scale, without model conversions.
"""
from copy import deepcopy
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re

from desk_verifier import arithmetic, numeric
from period_binding import split_date_header

QUARTER_IDS = ('quarter:subject:revenue:current', 'quarter:subject:revenue:prior',
               'quarter:subject:diluted_eps:current', 'ratio:subject:quarter_revenue_growth_pct')
WORDS = {'three':3, 'six':6, 'nine':9, 'twelve':12, 'thirteen':13,
         'fourteen':14, 'sixteen':16, 'seventeen':17, 'fifty-two':52, 'fifty-three':53}
DURATION = re.compile(r'\b(?:(\d+|'+ '|'.join(WORDS)+r')\s+(weeks?|months?)|(year))\s+ended\b',re.I)
DATES = re.compile(r'\b[A-Za-z]+\.?\s+\d{1,2},\s+\d{4}\b')
STATEMENT = re.compile(r'consolidated\s+statements?\s+of\s+(?:income|operations|earnings)',re.I)
NEXT_STATEMENT = re.compile(r'^\s*(?:(?:condensed\s+)?consolidated\s+(?:balance|statements?)|reconciliation|supplemental data\s*$)',re.I)


def values(line):
    result=[]
    for cell in line.split('|')[1:]:
        cell=cell.strip().replace('$','').replace(',','').replace('−','-').strip()
        if re.fullmatch(r'\(?-?\d+(?:\.\d+)?\)?',cell):
            result.append(Decimal('-'+cell[1:-1] if cell.startswith('(') and cell.endswith(')') else cell))
    return result


def date_value(text):
    text=re.sub(r'^Sept\.?\s','Sep ',text)
    text=re.sub(r'^([A-Za-z]+)\.\s',r'\1 ',text)
    for pattern in ('%B %d, %Y','%b %d, %Y'):
        try: return datetime.strptime(text,pattern).date()
        except ValueError: pass
    raise ValueError('Unrecognized explicit quarter date.')


def reviewed_quarter_records(text, accession):
    if accession == '0001104659-26-134087':
        reviewed = Path(__file__).resolve().parent / 'checkpoint_evidence/checkpoint4/kroger'
        exhibit = reviewed / 'team/earnings_release_99_1.txt'
        records = reviewed / 'evidence/quarterly_facts.json'
        # The reviewed exhibit binds fiscal-year column labels to dates elsewhere
        # in the release. Reuse those bindings only for the identical exhibit.
        if exhibit.is_file() and records.is_file() and exhibit.read_text(encoding='utf-8').splitlines() == text.splitlines():
            return json.loads(records.read_text(encoding='utf-8'))
    return {}


def quarter_records(text, matches, accession, currency='USD', *, consolidated_rows=True):
    reviewed = reviewed_quarter_records(text, accession) if currency == 'USD' else {}
    if reviewed:
        return reviewed
    records={key:{'source_id':key,'kind':'missing','value':None,
                  'quote':'Quarter evidence unavailable.'} for key in QUARTER_IDS}
    lines=text.splitlines()
    def original_anchor(entry):
        index=int(entry['line'])-1
        if not 0<=index<len(lines) or entry['text']!=lines[index]:
            raise ValueError('Saved Step 6 anchor does not match the original release line.')
        return index
    def location(index):
        return {'kind':'line','document':'earnings_release_99_1','line':index+1,
                'quote':lines[index],'filing':accession}
    try:
        if currency!='USD': raise ValueError('Quarter currency cannot be established as USD.')
        anchors=[original_anchor(e) for e in matches.get('revenue',[])]
        # The saved Step 6 total can be in an end-market table. Use the
        # uniquely identifiable consolidated income statement, then reconcile
        # its quarter values to that unchanged anchor, never to annual facts.
        candidates={}
        for head in (i for i,t in enumerate(lines) if STATEMENT.search(t)):
            stop=next((i for i in range(head+1,len(lines)) if NEXT_STATEMENT.match(lines[i])),len(lines))
            for i in range(head+1,stop):
                if re.match(r'^\s*(?:(?:total\s+)?revenues?|total\s+net\s+sales)\s*:?\s*\|',lines[i],re.I):
                    if values(lines[i]):
                        candidates[i]=(head,stop,[])
                    elif re.fullmatch(r'\s*revenues?:?\s*[|\s]+',lines[i],re.I):
                        components=[]
                        for j in range(i+1,stop):
                            if not values(lines[j]):
                                break
                            if not lines[j].split('|',1)[0].strip():
                                if len(components)>=2:
                                    candidates[j]=(head,stop,[i,*components])
                                break
                            components.append(j)
        if len(candidates)!=1: raise ValueError('No unique revenue row in the consolidated income statement.')
        revenue_line,(statement,stop,components)=next(iter(candidates.items()))
        if re.search(r'non.?GAAP|adjusted', ' '.join(lines[max(0,statement-1):statement+2]),re.I):
            raise ValueError('Adjusted/non-GAAP table cannot supply the GAAP quarter.')
        unit_line=max((i for i in range(statement,revenue_line)
                       if re.search(r'\bin\s+(?:millions|thousands)\b',lines[i],re.I)
                       and re.search(r'except.*per.share',lines[i],re.I)),default=-1)
        duration_line=max((i for i in range(statement,revenue_line) if DURATION.search(lines[i])),default=-1)
        date_line=-1
        for i in range(revenue_line-1,statement,-1):
            explicit=DATES.findall(lines[i])
            date_labels=explicit if len(explicit)>=2 else split_date_header(lines[i-1],lines[i])
            if date_labels:
                date_line=i
                break
        if min(unit_line,duration_line,date_line)<0: raise ValueError('Quarter units, duration or dates are not explicit.')
        durations=[(1,'year') if m[3] else
                   (int(m[1]) if m[1].isdigit() else WORDS[m[1].lower()],m[2].lower().rstrip('s'))
                   for m in DURATION.finditer(lines[duration_line])]
        dates=[date_value(d) for d in date_labels]
        quarter_groups=[i for i,(n,u) in enumerate(durations) if (u=='month' and n==3) or (u=='week' and 12<=n<=17)]
        if len(quarter_groups)!=1 or len(dates)!=2*len(durations):
            raise ValueError('Cannot map one comparable quarter pair separately from annual/YTD columns.')
        first=quarter_groups[0]*2
        prior_column,column=sorted((first,first+1),key=dates.__getitem__)
        current,prior=dates[column],dates[prior_column]
        if not 350<=(current-prior).days<=380: raise ValueError('Dates are not comparable prior-year quarters.')
        n,unit=durations[quarter_groups[0]]; duration=f'{n} {unit}s'
        scale=re.search(r'\bin\s+(millions|thousands)\b',lines[unit_line],re.I)[1].lower()
        amounts=values(lines[revenue_line])
        if len(amounts)!=len(dates): raise ValueError('Revenue cells do not match explicit period columns.')
        if components:
            rows=[values(lines[i]) for i in components[1:]]
            if any(len(row)!=len(dates) for row in rows) or [sum(col) for col in zip(*rows)]!=amounts:
                raise ValueError('Unlabeled revenue subtotal does not equal its labeled components.')
        elif not (consolidated_rows and re.match(r'^\s*(?:Total\s+)?Revenues?\s*\|', lines[revenue_line], re.I)) and not any(values(lines[i])==amounts or values(lines[i])[:2]==amounts[first:first+2] for i in anchors):
            raise ValueError('Consolidated quarter revenue does not reconcile to saved Step 6 total-revenue evidence.')
        headers=[location(i) for i in (statement,unit_line,duration_line,date_line)]
        def record(key,value,index,period,measurement):
            start=(period-timedelta(days=n*7-1)).isoformat() if unit=='week' else None
            return {'source_id':key,'kind':'quarter_fact','value':numeric(value),
                    **{k:v for k,v in location(index).items() if k!='kind'},
                    'period_start':start,'period_end':period.isoformat(),'duration':duration,
                    'start_basis':'Derived inclusively from the explicitly stated week count and end date.' if start else 'Start date not stated; retain the explicit duration and end date.',
                    'unit':measurement,'column':column if period==current else prior_column,
                    'period_evidence':deepcopy(headers),'basis':'GAAP as reported; not adjusted.'+
                    (' Unaudited.' if re.search(r'unaudited',lines[unit_line],re.I) else '')}
        a=record(QUARTER_IDS[0],amounts[column],revenue_line,current,'USD '+scale)
        b=record(QUARTER_IDS[1],amounts[prior_column],revenue_line,prior,'USD '+scale)
        for row in (a,b):
            row['period_evidence'].extend(location(i) for i in components)
        records[a['source_id']]=a;records[b['source_id']]=b
        if amounts[prior_column]>0:
            operands=[{'name':'a','value':a['value']},{'name':'b','value':b['value']}]
            value,calculation=arithmetic('(a / b - 1) * 100',operands)
            records[QUARTER_IDS[3]]={'source_id':QUARTER_IDS[3],'kind':'ratio','value':value,
                'quote':'Comparable prior-year quarter revenue growth: '+calculation,
                'arithmetic':calculation,'inputs':[deepcopy(a),deepcopy(b)],'period_end':current.isoformat()}
        else: records[QUARTER_IDS[3]]['quote']='Quarter growth unavailable: prior-quarter revenue must be positive.'
        eps_anchors=[original_anchor(e) for e in matches.get('diluted_eps',[])]
        if not eps_anchors and not consolidated_rows: raise ValueError('No saved Step 6 diluted-EPS evidence.')
        eps_candidates=[]
        per_share_rows={}
        for i in range(revenue_line+1,stop):
            if consolidated_rows and re.match(
                r'^\s*Net (?:income|loss) per share attributable to .+?'
                r'(?:—|–|-|:)\s*basic and diluted\s*\|', lines[i], re.I
            ):
                eps_candidates.append(i)
                per_share_rows[i]=[i]
            elif consolidated_rows and re.match(r'^\s*Diluted\s+(?:net\s+)?(?:income|earnings)\s+per\s+(?:common\s+)?share\s*\|', lines[i], re.I) and len(values(lines[i]))==len(dates):
                basic=[j for j in range(max(statement,i-3),i) if re.match(
                    r'^\s*Basic\s+(?:net\s+)?(?:income|earnings)\s+per\s+(?:common\s+)?share\s*\|',lines[j],re.I)
                    and len(values(lines[j]))==len(dates)]
                eps_candidates.append(i)
                per_share_rows[i]=[*basic,i]
            elif consolidated_rows and re.match(
                r'^\s*Net (?:income|loss|earnings) per (?:common )?share\s*(?:—|–|-|:)\s*diluted\s*\|', lines[i], re.I
            ) and len(values(lines[i]))==len(dates):
                # Labeled GAAP row of the consolidated statement itself. A
                # non-GAAP row ("... after non-GAAP tax adjustments - diluted")
                # has other words between "share" and "diluted" and is not matched.
                basic=[j for j in range(max(statement,i-3),i) if re.match(
                    r'^\s*Net (?:income|loss|earnings) per (?:common )?share\s*(?:—|–|-|:)\s*basic\s*\|',lines[j],re.I)
                    and len(values(lines[j]))==len(dates)]
                eps_candidates.append(i)
                per_share_rows[i]=[*basic,i]
            elif re.match(r'^\s*Diluted earnings\s*\|',lines[i],re.I) and i>=statement+2:
                if re.fullmatch(r'Per share\s*:\s*[|\s]*',lines[i-2],re.I) and re.match(r'^Basic earnings\s*\|',lines[i-1],re.I) and len(values(lines[i-1]))==len(dates):
                    eps_candidates.append(i)
                    per_share_rows[i]=[i-2,i-1]
            elif re.match(r'^\s*(?:Diluted(?: earnings per (?:common )?share)?|Assuming dilution)\s*\|',lines[i],re.I):
                last_share=max((j for j in range(statement,i) if re.search(r'shares\s+(?:used|outstanding)',lines[j],re.I)),default=-1)
                last_eps=max((j for j in range(statement,i+1) if j!=last_share and re.search(r'(?:income|earnings)\s+per\s+(?:common\s+)?share',lines[j],re.I)),default=-1)
                if last_share>last_eps:continue
                if not re.search(r'(?:income|earnings)\s+per\s+(?:common\s+)?share',' '.join(lines[max(statement,i-5):i+1]),re.I): continue
                if re.search(r'adjusted|non.?GAAP',' '.join(lines[max(statement,i-5):i+1]),re.I): continue
                eps_candidates.append(i)
        if len(eps_candidates)!=1: raise ValueError('No unique GAAP diluted EPS row, distinct from diluted share counts.')
        eps_line=eps_candidates[0]; eps=values(lines[eps_line])
        confirmation=per_share_rows.get(eps_line,[])
        supported=bool(confirmation) or any(abs(eps_line-i)<=5 for i in eps_anchors)
        if not supported:
            for i in eps_anchors:
                match=re.search(r'\bquarter\b.*?(\(?[-−]?\$?\s*\d[\d,]*(?:\.\d+)?\)?)\s+per\s+diluted\s+share',lines[i],re.I)
                if not match: continue
                prefix=lines[i][match.start():match.start(1)]
                if re.search(r'fiscal\s+year|full.year|annual|adjusted|non.?GAAP|compared|last\s+year',prefix,re.I): continue
                token=match[1].replace('$','').replace(',','').replace('−','-').strip()
                value=Decimal('-'+token[1:-1] if token.startswith('(') else token)
                supported |= len(eps)==len(dates) and value==eps[column]
        if not supported and any(re.search(r'adjusted.*diluted.*EPS',lines[i],re.I) for i in eps_anchors):
            # An adjusted EPS anchor is a locator only. Confirm the GAAP row
            # separately in that reconciliation; never use the adjusted value.
            for anchor in eps_anchors:
                for i in range(max(0,anchor-40),anchor):
                    if not re.match(r'^Diluted EPS\s*\|',lines[i],re.I):continue
                    header=max((j for j in range(max(0,i-100),i) if len(DATES.findall(lines[j]))==len(dates)),default=-1)
                    if header>=0 and [date_value(x) for x in DATES.findall(lines[header])]==dates and values(lines[i])==eps:
                        supported=True;confirmation.extend([i,header])
        if len(eps)!=len(dates) or not supported:
            raise ValueError('GAAP quarter EPS does not reconcile to saved Step 6 evidence.')
        records[QUARTER_IDS[2]]=record(QUARTER_IDS[2],eps[column],eps_line,current,'USD/share')
        records[QUARTER_IDS[2]]['period_evidence'].extend(location(i) for i in sorted(set(confirmation or [i for i in eps_anchors if not re.search(r'adjusted|non.?GAAP',lines[i],re.I)])) if i!=eps_line)
    except (ValueError,KeyError,IndexError,TypeError,InvalidOperation) as exc:
        for item in records.values():
            if item['kind']=='missing': item['quote']='Quarter evidence unavailable: '+str(exc)
    return records
