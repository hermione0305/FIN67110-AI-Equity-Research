"""Conservative EDGAR discovery, evidence registry and reproducible spinoff scores."""
from __future__ import annotations
import argparse
from copy import deepcopy
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal,InvalidOperation
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urljoin,urlparse,parse_qs
from uuid import uuid4
from .resume import RunState,atomic_json,cache_sources,manifest_records

ROOT=Path(__file__).resolve().parents[1]
REGISTRATIONS={'10-12B','10-12B/A','10-12G','10-12G/A','10','10/A'}
DATE=r'(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}'
FIELDS=('parent_name','parent_cik','distribution_ratio','record_date','distribution_date','shares_at_separation','insider_percent','equity_awards','ticker','calendar','us_listing')


def default_factors():return json.loads((Path(__file__).with_name('factors.json')).read_text())
def put(path,value):atomic_json(path,value)
def val(row,key):return (row.get('facts',{}).get(key) or {}).get('value')
def ds(text):return datetime.strptime(re.sub(r'\s+',' ',text),'%B %d, %Y').date().isoformat()
def canonical(text):return re.sub(r'[^A-Z0-9]','',text.upper())


class SecClient:
    """At most one request per 0.6 seconds, including redirects; no hidden retries."""
    def __init__(self,user_agent,folder,*,get=None,clock=time.monotonic,sleep=time.sleep,cache_from=None,refresh_latest=False,max_downloads=None):
        if not user_agent or '@' not in user_agent:raise ValueError('Set SEC_USER_AGENT with a contact email in .env.')
        import requests
        self.user_agent=user_agent;self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True)
        self.request=get or requests.get;self.clock=clock;self.sleep=sleep;self.last=None;self.manifest=[]
        self.counts={'cache_hits':0,'downloads':0,'requests':0,'candidates_total':0,'candidates_selected':0,
                     'candidates_started':0,'candidates_completed':0,'filings_started':0,'filings_completed':0,
                     'documents_parsed':0,'documents_reused':0,'exhibits_skipped':0,'filings_skipped':0}
        self.cache_from=Path(cache_from[0] if isinstance(cache_from,(list,tuple)) else cache_from) if cache_from else None
        if self.cache_from and (self.cache_from/'edgar_cache').is_dir():self.cache_from/= 'edgar_cache'
        self.cache_roots=[]
        if cache_from:
            roots=cache_from if isinstance(cache_from,(list,tuple)) else [cache_from]
            self.cache_roots=[p/'edgar_cache' if (p/'edgar_cache').is_dir() else p for p in cache_sources(roots)]
        self.parsed_roots=[p.parent/'documents' for p in self.cache_roots]
        self.cache_inventory={}
        for root in self.cache_roots:
            self.cache_inventory[root]={r.get('cache_key',hashlib.sha256(r['url'].encode()).hexdigest()):r.get('sha256') for r in manifest_records(root/'manifest.json')}
        self.parsed_from=self.parsed_roots[0] if self.parsed_roots else None
        self.failures=[]
        self.refresh_latest=refresh_latest;self.max_downloads=max_downloads
    def record(self,event,**detail):
        if event in self.counts:self.counts[event]+=1
        snapshot={'event':event,**self.counts,**detail}
        put(self.folder.parent/'progress.json',snapshot)
        with (self.folder.parent/'progress.jsonl').open('a') as stream:stream.write(json.dumps(snapshot)+'\n')
    def get(self,url):
        requested=url
        for _ in range(6):
            parsed=urlparse(url)
            if parsed.scheme!='https' or parsed.hostname not in {'www.sec.gov','data.sec.gov'} or parsed.username:
                raise ValueError('Only SEC HTTPS origins are allowed.')
            key=hashlib.sha256(url.encode()).hexdigest();path=self.folder/key
            current_quarter=f'/full-index/{date.today().year}/QTR{(date.today().month-1)//3+1}/master.idx'
            refresh=self.refresh_latest and (url.endswith('/company_tickers_exchange.json') or bool(re.search(r'/submissions/CIK\d+\.json$',url)) or url.endswith(current_quarter))
            if path.exists():
                self.record('cache_hits',url=url,cache_path=str(path))
                print(f"[SEC cache {self.counts['cache_hits']}; downloads {self.counts['downloads']}] {url}",flush=True)
                return path.read_bytes()
            shared=None;shared_bytes=None
            for root in self.cache_roots:
                expected=self.cache_inventory[root].get(key)
                candidate=root/key
                if not expected or not candidate.is_file():continue
                data=candidate.read_bytes()
                if hashlib.sha256(data).hexdigest()==expected:shared=candidate;shared_bytes=data;break
            if shared and shared.is_file() and not refresh:
                self.record('cache_hits',url=url,cache_path=str(shared))
                print(f"[SEC cache {self.counts['cache_hits']}; downloads {self.counts['downloads']}] {url}",flush=True)
                return shared_bytes
            if self.max_downloads is not None and self.counts['requests']>=self.max_downloads:
                self.failures.append({'url':url,'retryable':True,'error':'Diagnostic network request budget reached'})
                raise ValueError('Diagnostic network request budget reached; coverage is incomplete.')
            if self.last is not None:self.sleep(max(0,0.6-(self.clock()-self.last)))
            self.last=self.clock()
            self.counts['requests']+=1
            try:response=self.request(url,headers={'User-Agent':self.user_agent,'Accept-Encoding':'gzip, deflate'},timeout=45,allow_redirects=False)
            except Exception as exc:
                self.failures.append({'url':url,'retryable':True,'error':type(exc).__name__})
                raise
            if response.status_code in (301,302,303,307,308):url=urljoin(url,response.headers.get('Location',''));continue
            if response.status_code!=200:
                self.failures.append({'url':url,'retryable':response.status_code in (403,408,425,429) or response.status_code>=500,'error':f'HTTP {response.status_code}'})
                raise ValueError(f'EDGAR HTTP {response.status_code}: {url}')
            path.write_bytes(response.content)
            self.manifest.append({'requested_url':requested,'url':url,'cache_key':key,
                                  'sha256':hashlib.sha256(response.content).hexdigest(),'retrieved_at':datetime.now(timezone.utc).isoformat()})
            put(self.folder/'manifest.json',self.manifest)
            self.record('downloads',url=url,bytes=len(response.content))
            print(f"[SEC download {self.counts['downloads']}; cache {self.counts['cache_hits']}] {url}",flush=True)
            return response.content
        raise ValueError('Too many SEC redirects.')
    def text(self,url):return self.get(url).decode('utf-8',errors='replace')
    def json(self,url):
        try:return json.loads(self.text(url))
        except json.JSONDecodeError:
            self.failures.append({'url':url,'retryable':True,'error':'Invalid JSON response'})
            raise


def parse_index(text):
    return list(iter_index(text))


def iter_index(text):
    # splitlines() creates another full index-sized list before parsing. Yield
    # rows instead: the multi-decade scan must not retain every unrelated 8-K.
    for line in re.finditer(r'[^\r\n]+',text):
        parts=line[0].split('|')
        if len(parts)!=5 or not parts[0].strip().isdigit():continue
        cik,name,form,day,path=parts
        yield {'cik':str(int(cik)),'name':name,'form':form,'date':day,'path':path}


def document(form,cik,day,accession,url,text):
    return {'form':form,'cik':str(int(cik)),'date':day,'accession':accession,'url':url,'text':text}


def paragraphs(doc):
    section='Document'
    for i,line in enumerate(doc['text'].splitlines(),1):
        line=line.strip()
        if not line:continue
        if len(line)<160 and (line.isupper() or re.match(r'^(?:Item\s+\d|Summary|The Spin|Security Ownership|Executive Compensation)',line,re.I)):section=line
        yield line,{'filing':doc['accession'],'form':doc['form'],'document':doc['url'],'section':section,'line':i,'quote':line,'filing_date':doc['date'],'cik':doc['cik']}


def make_fact(value,source):return {'value':value,'sources':[source]}


def html_text(raw):
    """Keep narrative outside p/tr as well as whole numerical table rows."""
    from bs4 import BeautifulSoup,NavigableString,Comment,Declaration,Doctype,ProcessingInstruction
    page=BeautifulSoup(raw.decode('utf-8',errors='replace'),'html.parser')
    for node in page(['script','style']):node.decompose()
    lines=[];parts=[]
    def flush():
        if parts:
            text=re.sub(r'\s+',' ',' '.join(parts)).strip()
            if text:lines.append(text)
            parts.clear()
    def visit(node):
        if isinstance(node,(Comment,Declaration,Doctype,ProcessingInstruction)):return
        if isinstance(node,NavigableString):
            if node.strip():
                paragraphs=re.split(r'\n[ \t\r]*\n',str(node))
                for i,paragraph in enumerate(paragraphs):
                    if i:flush()
                    if paragraph.strip():parts.append(paragraph.strip())
            return
        name=getattr(node,'name','')
        if name in {'p','h1','h2','h3','h4','li'} or (name=='tr' and not node.find('tr')):
            flush();text=' '.join(node.stripped_strings)
            if text:lines.append(re.sub(r'\s+',' ',text))
            return
        block=name in {'div','table','tr','section','article','br'}
        if block:flush()
        for child in getattr(node,'children',[]):visit(child)
        if block:flush()
    visit(page);flush();return '\n'.join(lines)


def information_statement(docs):
    return any(re.search(r'(?im)^\s*(?:PRELIMINARY\s+)?INFORMATION\s+STATEMENT\b',d['text']) for d in docs)


def extract(docs,companies):
    """Accept explicit, unambiguous language only. Latest conflicting facts stay blank.

    This intentionally recognizes a narrow grammar; saved evidence review can
    supply other facts in a reviewed registry copy; each quote/value must be checked.
    """
    candidates={key:[] for key in FIELDS}
    identities={}
    for cik,c in companies.items():identities.setdefault(canonical(c['name']),[]).append(cik)
    aliases={}
    # Resolve only an explicitly defined alias of an exact SEC identity. No
    # fuzzy company-name guessing and no full-company regex per paragraph.
    for doc in docs:
        for text,source in paragraphs(doc):
            for m in re.finditer(r'\(\s*[“"]([^”"]{1,60})[”"]',text):
                prefix=text[max(0,m.start()-400):m.start()].rstrip()
                folded=canonical(prefix);possible=[]
                for name,known in identities.items():
                    if not folded.endswith(name):continue
                    for cik in known:
                        tokens=re.findall(r'\w+',companies[cik]['name'])
                        if tokens and re.search(r'(?<!\w)'+r'\W+'.join(re.escape(t) for t in tokens)+r'\W*$',prefix,re.I):possible.append(cik)
                if len(possible)==1:aliases.setdefault(possible[0],[]).append((m[1],source))
    def add(key,value,source,day):candidates[key].append((day,value,source))
    for doc in docs:
        for text,source in paragraphs(doc):
            day=doc['date']
            patterns={
              'distribution_date':r'\bdistribution (?:occurred|was completed|will occur|will be completed) on ('+DATE+r')',
              'record_date':r'\brecord date (?:is|was|will be) ('+DATE+r')',
              'distribution_ratio':r'\b(?:distribution ratio (?:is|was|will be)|ratio of)\s+([^.;]+?\b(?:for|per)\b[^.;]+?)(?:\.|;|$)',
              'shares_at_separation':r'\b([\d,]+) shares (?:of (?:our )?common stock )?(?:will be |were |are )?outstanding (?:immediately )?(?:after|following|at) (?:the )?(?:distribution|separation)',
              'insider_percent':r'\bdirectors and executive officers as a group\b[^%\n]{0,120}?([\d.]+)\s*%',
              'ticker':r'\b(?:trading|ticker) symbol\s+[“"\']?([A-Z][A-Z0-9.-]{0,14})\b'}
            if re.search(r'\b(?:assum\w*|pro forma|hypothetical)\b',text,re.I):patterns.pop('distribution_ratio',None)
            for key,pattern in patterns.items():
                for m in re.finditer(pattern,text,re.I if key!='ticker' else 0):
                    value=m[1].strip()
                    if re.search(r'\[[^\]]*[•●][^\]]*\]|\b(?:TBD|to be determined)\b',value,re.I):continue
                    try:
                        if key.endswith('_date'):value=ds(value)
                        if key=='shares_at_separation':value=str(int(value.replace(',','')))
                        if key=='insider_percent':
                            n=Decimal(value)
                            if not 0<=n<=100:continue
                            value=str(n)
                    except (ValueError,InvalidOperation):continue
                    # More than one ownership percentage could be a multi-class
                    # or before/after table. Never select one by position.
                    if key=='insider_percent' and len(re.findall(r'\d[\d.]*\s*%',text))!=1:continue
                    add(key,value,source,day)
            for key,pattern in [
                ('record_date',r'\brecord date(?: for the distribution)? (?:is|was|will be)(?: the close of business)?(?: on)? ('+DATE+r')'),
                ('distribution_date',r'\bdistribution date (?:is|was|will be)(?: expected to be)?(?: on)? ('+DATE+r')')]:
                for match in re.finditer(pattern,text,re.I):add(key,ds(match[1]),source,day)
            if not re.search(r'\b(?:assum\w*|pro forma|hypothetical)\b',text,re.I):
                ratio=re.search(r'\b(?:one|two|three|four|five|\d+(?:\.\d+)?) shares? of [^.;]{1,120}?\bfor every (?:one |two |three |four |five |\d+ )?shares? of [^.;]{1,100}',text,re.I)
                if ratio and '[•]' not in ratio[0]:add('distribution_ratio',ratio[0],source,day)
            if re.search(r'\bno equity awards tied to our common stock (?:will be|were) granted in connection with the (?:separation|distribution)',text,re.I):add('equity_awards',False,source,day)
            elif re.search(r'\bequity awards tied to our common stock (?:will be|were) granted in connection with the (?:separation|distribution)',text,re.I):add('equity_awards',True,source,day)
            if re.search(r'\b(?:NASDAQ|New York Stock Exchange|NYSE)\b',text):
                exchange='NASDAQ' if 'NASDAQ' in text else 'NYSE'
                # Listing claims need explicit common shares and an exchange.
                if re.search(r'\b(?:list|listing|listed|trade|trading)\b',text,re.I):
                    add('calendar',exchange,source,day);add('us_listing',True,source,day)
            if re.search(r'\b(?:distribut(?:e|ed|ing|ion)|spin-off|wholly owned subsidiary of)\b',text,re.I):
                # Avoid building thousands of distinct regexes (and thrashing
                # re's pattern cache) when a literal company name is absent.
                # IGNORECASE also equates ASCII I with dotted/dotless I. For
                # non-ASCII names, retain the original regex-only path.
                folded_text=text.casefold().replace('\u0131','i').replace('i\u0307','i')
                matches=[(cik,c) for cik,c in companies.items() if cik!=doc['cik']
                    and (not c['name'].isascii() or c['name'].lower() in folded_text) and re.search(
                    r'(?<!\w)'+re.escape(c['name'])+r'\s+(?:will distribute|distributed|completed the (?:distribution|spin-off))\b',text,re.I)]
                for cik,defined in aliases.items():
                    if cik==doc['cik']:continue
                    for alias,proof in defined:
                        if (re.search(r'(?<!\w)'+re.escape(alias)+r'\s+(?:will distribute|distributed|completed (?:the |its )?(?:previously announced )?(?:distribution|spin-off))\b',text,re.I)
                            or re.search(r'\bwholly owned subsidiary of\s+'+re.escape(alias)+r'\b',text,re.I)):
                            c=dict(companies[cik]);c['alias_source']=proof;matches.append((cik,c));break
                matches=list({cik:c for cik,c in matches}.items())
                if len(matches)==1:
                    cik,c=matches[0]
                    if cik!=doc['cik']:
                        proof={**source,'identity_source':c['source']}
                        if c.get('alias_source'):proof['alias_source']=c['alias_source']
                        add('parent_name',c['name'],proof,day)
                        add('parent_cik',cik,proof,day)
    result={}
    for key,rows in candidates.items():
        if not rows:result[key]=None;continue
        latest=max(r[0] for r in rows);rows=[r for r in rows if r[0]==latest]
        values={json.dumps(r[1]) for r in rows}
        result[key]={'value':rows[0][1],'sources':[r[2] for r in rows]} if len(values)==1 else None
    return result


def completed_distribution(doc,child_name=None):
    if doc['form']!='8-K':return None
    for text,source in paragraphs(doc):
        if child_name and child_name.casefold() not in text.casefold():continue
        action=re.search(r'\bcompleted (?:the |its )?(?:previously announced )?(?:spin-off|separation|distribution)\b',text,re.I)
        if not action:continue
        anchors=list(re.finditer(r'\bon ('+DATE+r')',text[:action.start()],re.I))
        if not anchors:continue
        match=anchors[-1]
        if action.start()-match.end()>1400 or re.search(DATE,text[match.end():action.start()]):continue
        return {**make_fact(ds(match[1]),source),'filing_date':doc['date'],'completed':True}
    return None


def establish_events(row,parent_docs,own_docs):
    parent=val(row,'parent_cik');actual=[];announced=[]
    for doc in parent_docs:
        if doc['cik']!=parent:continue
        # Require new company's name in the parent's distribution sentence.
        event=completed_distribution(doc,row['name'])
        if event:actual.append(event)
        elif doc['form']=='8-K':
            for text,source in paragraphs(doc):
                if row['name'].casefold() not in text.casefold():continue
                match=re.search(r'\bwill distribute\b[^.]*?\bon ('+DATE+r')',text,re.I)
                if match:announced.append({**make_fact(ds(match[1]),source),'filing_date':doc['date'],'completed':False})
    dates={e['value'] for e in actual}
    if len(dates)==1:
        row['parent_distribution']=actual[-1]
        row['facts']['distribution_date']=actual[-1]
    elif not actual and announced:
        latest=max(e['filing_date'] for e in announced)
        recent=[e for e in announced if e['filing_date']==latest]
        if len({e['value'] for e in recent})==1:
            row['parent_distribution']=recent[-1]
            row['facts']['distribution_date']=recent[-1]
    day=val(row,'distribution_date')
    for doc in own_docs:
        if doc['cik']!=row['cik']:continue
        if doc['form']=='CERT':
            for text,source in paragraphs(doc):
                if re.search(r'\b(?:approved|certif(?:y|ies)|admitted)\b',text,re.I):row['listing_evidence']=make_fact(True,source)
        if day and doc['date']>day and doc['form'] in {'10-Q','10-K','4'}:
            # Required filing-list proxy for trading, not proof of liquidity.
            source={'filing':doc['accession'],'form':doc['form'],'document':doc['url'],
                    'section':'Own EDGAR filing index','line':None,'quote':f"{doc['cik']} | {doc['form']} | {doc['date']}",'filing_date':doc['date']}
            row['trading_evidence']=make_fact(doc['date'],source)


def drop_reason(row):
    reasons=list(row.get('drop_evidence',[]))
    if not row.get('information_statement') and row.get('inspection_complete',True):
        reasons.append({'reason':'no information statement in inspected registration/amendments',
                        'date':row['registration_date'],'source':row.get('registration_source',{})})
    if not reasons:return None
    later=row.get('parent_distribution')
    if later and later.get('filing_date','')>max(r['date'] for r in reasons):return None
    return reasons[0]['reason'],reasons[0]['source']


def stage(row,asof,window):
    if not row.get('trading_evidence'):return 'listing approved' if row.get('listing_evidence') else 'registered'
    day=val(row,'distribution_date')
    if not day:return 'trading'
    elapsed=(asof-date.fromisoformat(day)).days
    if 1<=elapsed<=window:return 'in its window'
    return 'past its window' if elapsed>window else 'trading'


def validate_factors(config):
    if type(config.get('window_days')) is not int or config['window_days']<1:raise ValueError('window_days must be a positive integer.')
    if set(config['factors'])!={'market_cap','insider_ownership','equity_incentives'}:raise ValueError('Unknown/missing factor.')
    for f in config['factors'].values():
        if f['direction'] not in {'lower','higher'} or not 0<=Decimal(str(f['weight']))<=100:raise ValueError('Invalid direction or weight.')


def screen(registry,start,asof,config):
    validate_factors(config)
    out={key:[] for key in ['ranked','unranked','watch','dropped','outside_window','excluded_before_start']}
    out['settings']={'window_days':config['window_days']}
    pool=[]
    for original in registry:
        row=deepcopy(original);row['stage']=stage(row,asof,config['window_days'])
        dropped=drop_reason(row)
        if dropped:
            row['reasons']=[dropped[0]];row['drop_source']=dropped[1];out['dropped'].append(row);continue
        day=val(row,'distribution_date')
        if day and date.fromisoformat(day)<start:out['excluded_before_start'].append(row);continue
        missing=[key for key in ('distribution_date','record_date') if not val(row,key)]
        watch_qualified=row.get('information_statement') is True or bool(row.get('parent_distribution'))
        if missing:
            row['reasons']=['Missing required date: '+', '.join(missing)];out['unranked'].append(row)
            if not row.get('trading_evidence') and watch_qualified:out['watch'].append(deepcopy(row))
            continue
        if not row.get('trading_evidence'):
            if watch_qualified:out['watch'].append(row)
            else:row['reasons']=['Spinoff qualification is not established.'];out['unranked'].append(row)
            continue
        if row['stage']!='in its window':out['outside_window'].append(row);continue
        inputs={'market_cap':None,'insider_ownership':val(row,'insider_percent'),'equity_incentives':val(row,'equity_awards')}
        if type(inputs['equity_incentives']) is not bool:inputs['equity_incentives']=None
        price=row.get('first_price') or {};shares=val(row,'shares_at_separation')
        if price.get('close') is not None and price.get('trading_date') and shares is not None:
            try:
                close=Decimal(str(price['close']));count=Decimal(str(shares))
                if (close.is_finite() and count.is_finite() and close>0 and count>0
                        and date.fromisoformat(price['trading_date'])>date.fromisoformat(day)):
                    inputs['market_cap']=str(close*count)
            except (InvalidOperation,ValueError):pass
        row['inputs']=inputs;pool.append(row)
    # Fixed per-factor cohorts: missing OTHER factors never remove a name from
    # this factor's population, and setting a weight to zero cannot change it.
    for row in pool:
        scores={};reasons=[]
        if row.get('inspection_error'):reasons.append(row['inspection_error'])
        if not val(row,'us_listing'):reasons.append('US listing is not established.')
        if not val(row,'parent_cik'):reasons.append('Missing parent CIK; parent distribution not verified.')
        if not row.get('parent_distribution'):reasons.append('Parent distribution 8-K is not verified.')
        elif row['parent_distribution'].get('completed') is False:reasons.append('Parent 8-K announces a distribution but does not confirm completion.')
        for key,f in config['factors'].items():
            value=row['inputs'][key];weight=Decimal(str(f['weight']))
            normalized=None
            if value is not None:
                if key=='equity_incentives':
                    normalized=Decimal(int(bool(value)))
                    if f['direction']=='lower':normalized=1-normalized
                else:
                    cohort=[Decimal(str(r['inputs'][key])) for r in pool if r['inputs'][key] is not None]
                    n=len(cohort);v=Decimal(str(value))
                    if n==1:normalized=Decimal(1)
                    else:
                        better=sum(x>v if f['direction']=='lower' else x<v for x in cohort)
                        ties=sum(x==v for x in cohort)
                        normalized=(Decimal(better)+Decimal(ties-1)/2)/Decimal(n-1)
            points=Decimal(0) if weight==0 else (None if normalized is None else normalized*weight)
            scores[key]={'input':value,'normalized':str(normalized) if normalized is not None else None,
                         'weight':str(weight),'direction':f['direction'],'points':float(points) if points is not None else None,
                         'factor_source':f['source']}
            if points is None:reasons.append('Missing factor input: '+key)
        row['scores']=scores;row['total_points']=sum(Decimal(str(v['points'])) for v in scores.values() if v['points'] is not None)
        row['total_points']=str(row['total_points'])
        if reasons:row['reasons']=reasons;out['unranked'].append(row)
        else:out['ranked'].append(row)
    out['ranked'].sort(key=lambda r:(-Decimal(r['total_points']),r['cik']))
    return out


def citation(fact):
    if not fact:return 'missing'
    sources=[]
    for source in fact.get('sources',[]):
        sources.append(source)
        if source.get('identity_source'):sources.append(source['identity_source'])
        if source.get('alias_source'):sources.append(source['alias_source'])
    return ' | '.join(f"{s.get('form','')} {s.get('filing','')}; {s.get('document','')}; section={s.get('section','')}; line={s.get('line')}; quote: {s.get('quote','')}" for s in sources)


def render(result,run_day,price_day,index_day,warnings):
    lines=[f'Run date: {run_day} | Price data date: {price_day} | EDGAR index date: {index_day}','',
      '# Spinoff screen','',
      f"Window: days 1 through {result.get('settings',{}).get('window_days',90)} calendar days after distribution, inclusive.",
      'Formula: continuous factor normalized score = (number of strictly worse inputs + (number of tied inputs - 1)/2) / (N - 1); a one-name cohort scores 1. Cohorts contain in-window names with that factor available. Lower/higher follows factors.json. Awards: confirmed own-share separation awards = 1; explicitly no awards = 0; unknown = missing. Points = normalized score × stated weight; total = sum of points. Zero weight = zero points. Never rescale weights.','']
    for title,key in [('Ranked names in their window','ranked'),('Unranked names and reasons','unranked'),('Watch list: registered names not yet trading','watch'),('Dropped names','dropped'),('Outside the window','outside_window')]:
        lines+=['## '+title,'']
        if not result[key]:lines+=['None identified.','']
        for row in result[key]:
            lines+=[f"### {row['name']} — CIK {row['cik']} — {row['stage']}"]
            if row.get('reasons'):lines+=['Reasons: '+'; '.join(row['reasons'])]
            if row.get('drop_source'):lines+=['Drop evidence: '+citation({'sources':[row['drop_source']]})]
            for field in FIELDS:
                f=row['facts'].get(field);missing=f is None or f.get('value') is None
                lines+=[f"- {field}: {'' if missing else f['value']} {'[missing]' if missing else ''}; {citation(f)}"]
            price=row.get('first_price');lines+=['First post-distribution Close: '+(f"{price.get('close','missing')} USD; trading date={price.get('trading_date','missing')}; {price.get('source_url')}" if price else 'missing; '+row.get('price_error','not established'))]
            for event in ['parent_distribution','listing_evidence','trading_evidence']:lines+=[event+': '+citation(row.get(event))]
            for factor,score in row.get('scores',{}).items():
                lines+=[f"- {factor}: input={score['input'] if score['input'] is not None else 'missing'}; direction={score['direction']}; normalized={score['normalized']}; weight={score['weight']}; points={score['points']}; factor choice: {score['factor_source']}"]
            if row.get('scores'):lines+=['Market cap arithmetic: first Close × shares_at_separation; sources and price trading date above.','Total points: '+row['total_points']]
            lines+=['']
    lines+=['## Coverage and limitations','',*warnings,
       'Only inspected EDGAR indexes and documents are evidence. Narrow explicit-language extraction leaves complex tables, ambiguous percentages, planned terms and unrecognized wording missing; it does not estimate them. Later filings may change planned dates. A post-distribution own 10-Q, 10-K or Form 4 is the requested trading proxy, not proof of first trading time, volume or liquidity. CERT is listing approval only. Public price history may omit the first required day; no later close substitutes. A failed retrieval makes coverage incomplete. These are current retrieved disclosures, not a point-in-time backtest.','',
       'screens, not recommendations']
    return '\n'.join(lines)+'\n'


def filing_url(row):
    accession=row.get('accession') or Path(row['path']).stem
    cik=str(int(row['cik']))
    folder=f'https://www.sec.gov/Archives/edgar/data/{cik}/{accession.replace("-","")}/'
    return accession,folder,folder+accession+'-index.html'


def note(client,event,**detail):
    if hasattr(client,'record'):client.record(event,**detail)


def base_document(form,kind):
    return kind==form or kind.startswith('EX-99')


def attachment_relevant(form,kind,description,docs):
    if base_document(form,kind):return True
    if re.search(r'\b(?:spin[ -]?off|distribution|separation|information statement)\b',description,re.I):return True
    context='\n'.join(d['text'] for d in docs)
    for line in context.splitlines():
        if not re.search(r'\b(?:spin[ -]?off|distribution|separation|beneficial|ownership|equity|incentive|awards|record date|outstanding)\b',line,re.I):continue
        for number in re.findall(r'\bExhibit\s+(\d+(?:\.\d+)?)\b',line,re.I):
            if kind.upper()=='EX-'+number.upper():return True
    if re.search(r'(?im)^\s*(?:PRELIMINARY\s+)?INFORMATION STATEMENT\s*$',context):
        return bool(re.search(r'\b(?:incentive|equity|stock ownership|stock award|restricted stock|beneficial ownership)\b',description,re.I))
    return False


def split_submission(raw):
    result=[]
    for m in re.finditer(br'<DOCUMENT>\s*(.*?)</DOCUMENT>',raw,re.I|re.S):
        chunk=m[1];kind=re.search(br'<TYPE>\s*([^\r\n<]+)',chunk,re.I)
        seq=re.search(br'<SEQUENCE>\s*([^\r\n<]+)',chunk,re.I)
        text=re.search(br'<TEXT>\s*(.*?)(?:</TEXT>|$)',chunk,re.I|re.S)
        if kind and text:result.append({'kind':kind[1].decode().strip(),'sequence':seq[1].decode().strip() if seq else str(len(result)+1),'raw':text[1]})
    return result


def spin_context(text):
    return bool(re.search(r'\b(?:spin[ -]?off|spun[ -]?off|separation|information statement)\b|\bdistribut(?:e|ed|ing|ion)\b[^.]{0,150}\b(?:common stock|shares|stockholders|shareholders)\b',text,re.I))


def filing_references(raw):
    from bs4 import BeautifulSoup
    page=BeautifulSoup(raw.decode('utf-8',errors='replace'),'html.parser');dashed=set()
    topic=re.compile(r'\b(?:information statement|spin[ -]?off|separation|distribution agreement|equity|incentive|stock award|beneficial|shares outstanding|record date|Form\s+10(?!-[KQ])\b)',re.I)
    def take(text):
        dashed.update(re.findall(r'\b\d{10}-\d{2}-\d{6}\b',text))
        for token in re.findall(r'/\d+/(\d{18})/',text):dashed.add(token[:10]+'-'+token[10:12]+'-'+token[12:])
    for link in page.find_all('a',href=True):
        context=link.find_parent(['p','tr']) or link
        if topic.search(context.get_text(' ',strip=True)):take(link['href'])
    for line in page.get_text('\n',strip=True).splitlines():
        if topic.search(line):take(line)
    return sorted(dashed)


def select_followups(listing,row,start,asof,docs):
    """Never date-filter registrations. Preserve old pending/explicit support.

    A completed distribution on/after start has its completion 8-K filed on/after
    start. Earlier ancillary filings are followed by evidence-qualified
    references, not by expanding an undated registration to all old 8-Ks.
    """
    day=val(row,'distribution_date')
    references={a for d in docs for a in d.get('referenced_accessions',[])}
    kept=[];skipped=[]
    for filing in listing:
        if filing['date']>asof.isoformat() or filing['form'] not in {'CERT','8-K'}:continue
        if (filing['form']=='CERT' or filing['date']>=start.isoformat()
                or filing['accession'] in references):kept.append(filing)
        else:skipped.append({**filing,'reason':'Pre-start ancillary 8-K without an evidence-qualified supporting reference. Older registrations remain inspected; a pending registration alone does not require every routine historical 8-K.'})
    return kept,skipped


def read_filing(client,row,output):
    """Read BOTH the EDGAR form index and filing-folder directory before exhibits."""
    from bs4 import BeautifulSoup
    accession,folder,index=filing_url(row)
    note(client,'filings_started',cik=row['cik'],accession=accession,form=row['form'])
    html=client.text(index)
    directory=client.json(folder+'index.json')
    available={item['name'] for item in directory['directory']['item']}
    soup=BeautifulSoup(html,'html.parser');documents=[];entries=[];legacy_descriptions={}
    for tr in soup.select('table.tableFile tr'):
        cells=tr.find_all('td')
        if len(cells)<4:continue
        link=cells[2].find('a',href=True)
        if not link:continue
        href=link['href'];parsed=urlparse(href)
        direct=parse_qs(parsed.query).get('doc',[parsed.path])[0]
        name=Path(direct).name;kind=cells[3].get_text(strip=True)
        if not name or name not in available:
            legacy_descriptions[cells[0].get_text(strip=True)]=cells[1].get_text(' ',strip=True)
            continue
        if (kind!=row['form'] and not kind.startswith('EX-')) or name.lower().endswith(('.xsd','.zip','.jpg','.png','.gif')):continue
        if kind.startswith('EX-101') or kind.startswith('EX-104'):
            note(client,'exhibits_skipped',accession=accession,name=name,reason='Structured XBRL/support files, not narrative separation evidence.')
            continue
        entries.append((name,kind,cells[1].get_text(' ',strip=True)))
    # Read the primary document and all press releases/information statements
    # first, even when only an exhibit mentions the spin-off.
    entries.sort(key=lambda pair:0 if base_document(row['form'],pair[1]) else 1)
    legacy={}
    if not any(kind==row['form'] for _,kind,_ in entries):
        # Pre-HTML indexes often have blank document links. The complete SEC
        # submission is the authoritative container, not an empty filing.
        complete=next((a for a in soup.find_all('a',href=True) if Path(urlparse(a['href']).path).name==accession+'.txt'),None)
        if complete:
            submission_url=urljoin(index,complete['href'])
            entries=[]
            for item in split_submission(client.get(submission_url)):
                kind=item['kind']
                if kind!=row['form'] and not kind.startswith('EX-'):continue
                name='sequence-'+item['sequence']+'.txt'
                entries.append((name,kind,legacy_descriptions.get(item['sequence'],kind)))
                legacy[name]=(item['raw'],submission_url+'#document-'+item['sequence'])
            entries.sort(key=lambda pair:0 if base_document(row['form'],pair[1]) else 1)
    for name,kind,description in entries:
        if not attachment_relevant(row['form'],kind,description,documents):
            note(client,'exhibits_skipped',accession=accession,name=name,reason='No separation context in primary document or EX-99 information statements/releases; unrelated contract/security exhibit.')
            continue
        if name in legacy:raw,url=legacy[name]
        else:url=folder+name;raw=client.get(url)
        destination=output/(accession+'_'+hashlib.sha256(name.encode()).hexdigest()[:12]+'.json')
        roots=[output]+(getattr(client,'parsed_roots',[]) or ([getattr(client,'parsed_from')] if getattr(client,'parsed_from',None) else []))
        cached=next((root/destination.name for root in roots if (root/destination.name).is_file()),None)
        if cached and cached.is_file():
            try:doc=json.loads(cached.read_text())
            except (ValueError,OSError):doc={}
            if (doc.get('url')==url and doc.get('accession')==accession and doc.get('form')==row['form']
                    and doc.get('cik')==row['cik'] and doc.get('date')==row['date']
                    and doc.get('normalization')=='fulltext-v4'
                    and (not doc.get('raw_sha256') or doc['raw_sha256']==hashlib.sha256(raw).hexdigest())):
                if doc.get('reference_policy')!='evidence-v3':doc['referenced_accessions']=filing_references(raw)
                doc['reference_policy']='evidence-v3'
                documents.append(doc);put(destination,doc)
                note(client,'documents_reused',cik=row['cik'],accession=accession,name=name,source=str(cached))
                print(f"Reused CIK {row['cik']} {accession}: {name}",flush=True)
                continue
        print(f"Parsing CIK {row['cik']} {row['form']} {accession}: {name} ({len(raw):,} bytes)",flush=True)
        if name.lower().endswith('.pdf'):
            import io
            from pypdf import PdfReader
            text='\n'.join(page.extract_text() or '' for page in PdfReader(io.BytesIO(raw)).pages)
        else:
            text=html_text(raw)
        doc=document(row['form'],row['cik'],row['date'],accession,url,text)
        doc['form_index']=index;doc['folder_index']=folder+'index.json';doc['document_type']=kind
        doc['raw_sha256']=hashlib.sha256(raw).hexdigest()
        doc['normalization']='fulltext-v4'
        doc['referenced_accessions']=filing_references(raw)
        doc['reference_policy']='evidence-v3'
        documents.append(doc)
        put(destination,doc)
        note(client,'documents_parsed',cik=row['cik'],accession=accession,name=name)
    if not documents:raise ValueError('No readable filing documents in '+index)
    note(client,'filings_completed',cik=row['cik'],accession=accession,form=row['form'])
    return documents


def own_filings(client,cik):
    url=f'https://data.sec.gov/submissions/CIK{int(cik):010d}.json'
    meta=client.json(url);blocks=[meta['filings']['recent']]
    for file in meta['filings'].get('files',[]):blocks.append(client.json('https://data.sec.gov/submissions/'+file['name']))
    rows=[]
    for block in blocks:
        for i,accession in enumerate(block.get('accessionNumber',[])):
            rows.append({'cik':str(int(cik)),'name':meta['name'],'form':block['form'][i],
                         'date':block['filingDate'][i],'accession':accession,'index_source':url})
    return rows


def index_range(start,end):
    for year in range(start.year,end.year+1):
        for quarter in range(1,5):
            day=date(year,3*(quarter-1)+1,1)
            if day>end or (year==start.year and quarter<(start.month-1)//3+1):continue
            yield f'https://www.sec.gov/Archives/edgar/full-index/{year}/QTR{quarter}/master.idx'


def discover_registrations(client,discovery_start,asof):
    grouped={};index_day='missing';warnings=[]
    for url in index_range(discovery_start,asof):
        try:
            for row in iter_index(client.text(url)):
                if row['date']>asof.isoformat():continue
                index_day=max(index_day,row['date']) if index_day!='missing' else row['date']
                if row['form'] in REGISTRATIONS:
                    grouped.setdefault(row['cik'],[]).append(row)
        except Exception as exc:warnings.append(str(exc))
    return grouped,index_day,warnings


def collect(start,asof,discovery_start,client,folder,only_ciks=None,state=None,limit=None):
    documents=folder/'documents';documents.mkdir(exist_ok=True)
    warnings=[f'Discovery indexes: {discovery_start} through {asof}. Registrations earlier than this range can be missed. Extend --discovery-start to inspect them.',
              'EDGAR index dates below are actual maximum filing dates in the retrieved indexes, not a claim of same-day completeness.']
    candidates=dict(state.rows) if state else {}
    if state:warnings.extend(state.warnings)
    preloaded={}
    if state:
        grouped=state.candidates;index_day=state.index_day;index_warnings=[]
        warnings.append('Continuation uses the saved candidate universe, as-of date and registration signatures; only durably completed results are skipped.')
    elif only_ciks:
        grouped={};index_day='missing';index_warnings=[]
        warnings.append('Bounded CIK scope: '+', '.join(only_ciks)+'. Uses own submission indexes including archives; not a market-wide screen.')
        for cik in only_ciks:
            try:
                listing=own_filings(client,cik);preloaded[cik]=listing
                eligible=[r for r in listing if r['date']<=asof.isoformat()]
                if eligible:index_day=max([r['date'] for r in eligible]+([] if index_day=='missing' else [index_day]))
                grouped[cik]=[r for r in eligible if r['form'] in REGISTRATIONS]
            except Exception as exc:index_warnings.append(str(exc))
        grouped={k:v for k,v in grouped.items() if v}
    else:grouped,index_day,index_warnings=discover_registrations(client,discovery_start,asof)
    warnings.extend(index_warnings)
    if state is None:
        state=RunState(folder,grouped,asof.isoformat());state.index_day=index_day
    if hasattr(client,'counts'):
        client.counts['candidates_total']=len(grouped);client.counts['candidates_selected']=len(grouped)
        if state:
            client.counts['candidates_completed']=sum(state.complete(c) for c in grouped)
            client.counts['candidates_reused']=client.counts['candidates_completed']
        client.record('discovery_complete')
    put(folder/'candidates.json',{'count':len(grouped),'registrations':grouped})
    warnings.append('Ancillary 8-K selection: on/after the distribution start plus evidence-qualified references to older support. All older registrations/amendments remain inspected. An undated registration does not expand to every historical routine 8-K. Unreferenced pre-start announcements may require manual review; missing facts are not inferred.')
    companies={}
    try:
        identity_url='https://www.sec.gov/files/company_tickers_exchange.json'
        data=client.json(identity_url)
        for values in data['data']:
            c=dict(zip(data['fields'],values));cik=str(int(c['cik']))
            companies[cik]={'name':c['name'],'ticker':c['ticker'],'exchange':c['exchange'],
                'source':{'document':identity_url,'section':'company identity','quote':json.dumps(c,sort_keys=True),'filing':'SEC company ticker/exchange index','form':'index','line':None}}
    except Exception as exc:warnings.append('Company identity lookup unavailable: '+str(exc))
    global_retryable=any(e['retryable'] for e in getattr(client,'failures',[]))
    processed=0
    for number,(cik,registrations) in enumerate(sorted(grouped.items()),1):
        if state and state.complete(cik):continue
        if only_ciks and cik not in only_ciks:continue
        if limit is not None and processed>=limit:break
        processed+=1;warning_start=len(warnings);failure_start=len(getattr(client,'failures',[]))
        note(client,'candidates_started',cik=cik)
        print(f'Inspecting registrant {number}/{len(grouped)} CIK {cik}; {len(registrations)} registrations',flush=True)
        docs=[];complete=True
        for registration in sorted(registrations,key=lambda r:r['date']):
            try:docs.extend(read_filing(client,registration,documents))
            except Exception as exc:complete=False;warnings.append(str(exc))
        if not docs:
            complete=False;warnings.append('No registration documents could be read for CIK '+cik+'; retained unranked with missing facts, not silently skipped.')
        row={'cik':cik,'name':registrations[-1]['name'],'registration_date':min(r['date'] for r in registrations),
             'registration_source':{'filing':filing_url(registrations[0])[0],'form':registrations[0]['form'],
               'document':filing_url(registrations[0])[2],'section':'Form index and filing folder','quote':'Information statement absent from inspected documents','line':None},
             'information_statement':information_statement(docs),
             'facts':extract(docs,companies),'parent_distribution':None,'trading_evidence':None,'listing_evidence':None,'drop_evidence':[],
             'inspection_complete':complete}
        # Incomplete inspection cannot prove absence. Keep for review instead.
        if not complete:row['information_statement']=None;row['inspection_error']='Incomplete registration inspection; information statement presence unknown.'
        for d in docs:
            for text,source in paragraphs(d):
                reason=None
                if re.search(r'\bwe are (?:an? |a registered )?(?:(?:closed|open)[ -]end |investment |mutual )fund\b',text,re.I):reason='fund'
                if re.search(r'\bregistering (?:our )?(?:already[ -]issued|existing) shares\b',text,re.I) and re.search(r'\bno (?:spin-off|distribution)\b',text,re.I):reason='registers existing shares without distribution'
                if reason:row['drop_evidence'].append({'reason':reason,'source':source,'date':d['date']})
        identity=companies.get(cik)
        if identity and identity['exchange'] in {'Nasdaq','NYSE','NYSE American','NYSE Arca'}:
            source=identity['source']
            for key,value in [('ticker',identity['ticker']),('calendar','NASDAQ' if identity['exchange']=='Nasdaq' else 'NYSE'),('us_listing',True)]:
                if not row['facts'].get(key):row['facts'][key]=make_fact(value,source)
        try:listing=preloaded[cik] if cik in preloaded else own_filings(client,cik)
        except Exception as exc:listing=[];warnings.append(str(exc));row['inspection_error']='Own filing list unavailable.'
        additional=[]
        followups,skipped=select_followups(listing,row,start,asof,docs)
        for r in skipped:note(client,'filings_skipped',cik=cik,accession=r['accession'],reason=r['reason'])
        print(f'CIK {cik}: {len(followups)} follow-up filings selected; {len(skipped)} pre-start ancillary 8-Ks skipped',flush=True)
        attempted=set()
        while followups:
            for r in followups:
                attempted.add(r['accession'])
                try:additional.extend(read_filing(client,r,documents))
                except Exception as exc:warnings.append(str(exc))
            # Recent releases can point to earlier supporting filings. Follow
            # those references to closure; never silently cap the evidence chain.
            followups,_=select_followups(listing,row,start,asof,docs+additional)
            followups=[r for r in followups if r['accession'] not in attempted]
        # Later own 8-K disclosures can supply definitive terms missing in Form 10.
        merged=extract(docs+additional,companies)
        for key,value in merged.items():
            if value is not None:row['facts'][key]=value
        parent_docs=[];parent=val(row,'parent_cik')
        if parent:
            try:parent_list=own_filings(client,parent)
            except Exception as exc:parent_list=[];warnings.append(str(exc))
            own_events=[event for d in additional if (event:=completed_distribution(d))]
            own_days={e['value'] for e in own_events}
            parent_start=max(start,date.fromisoformat(next(iter(own_days)))) if len(own_days)==1 else start
            # A completion 8-K cannot precede an independently confirmed event.
            # This uses a completed-event quote, never a planned/estimated date.
            parent_followups,parent_skipped=select_followups([r for r in parent_list if r['form']=='8-K'],row,parent_start,asof,docs+additional)
            for r in parent_skipped:note(client,'filings_skipped',cik=parent,accession=r['accession'],reason=r['reason'])
            for r in parent_followups:
                try:parent_docs.extend(read_filing(client,r,documents))
                except Exception as exc:warnings.append(str(exc))
        # List evidence is explicit and separate from extracted report text.
        list_docs=[document(r['form'],cik,r['date'],r['accession'],r['index_source'],'') for r in listing if r['date']<=asof.isoformat()]
        establish_events(row,parent_docs,additional+list_docs)
        candidates[cik]=row
        retryable=global_retryable or any(e['retryable'] for e in getattr(client,'failures',[])[failure_start:])
        if retryable:row['inspection_error']='Transient or interrupted source work remains; candidate must be retried before ranking.'
        if state:state.commit(row,warnings[warning_start:],retryable=retryable)
        if not retryable:note(client,'candidates_completed',cik=cik)
        else:note(client,'candidate_retryable_failed',cik=cik)
        # Append each completed candidate once instead of rewriting a growing
        # evidence registry after every candidate in a market-wide scan.
        with (folder/'registry.partial.jsonl').open('a') as stream:
            stream.write(json.dumps(row,ensure_ascii=False)+'\n')
        put(folder/'checkpoint.json',{'last_completed_cik':cik,'candidates_completed':len(candidates),
                                     'warning_count':len(warnings),'edgar_index_date':index_day,'asof':str(asof)})
        if hasattr(client,'counts'):print('Progress: '+json.dumps(client.counts),flush=True)
    if state:
        for record in state.records.values():warnings.extend(record.get('warnings',[]))
    return list(candidates.values()),list(dict.fromkeys(warnings)),index_day


def pending_row(cik,registrations):
    return {'cik':cik,'name':registrations[-1]['name'],'registration_date':min(r['date'] for r in registrations),
            'facts':{k:None for k in FIELDS},'information_statement':None,'inspection_complete':False,
            'inspection_error':'Candidate review has not completed.','unprocessed':True,
            'drop_evidence':[],'parent_distribution':None,'trading_evidence':None,'listing_evidence':None}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('start_date',type=date.fromisoformat,nargs='?')
    parser.add_argument('--discovery-start',type=date.fromisoformat,default=date(1994,1,1))
    parser.add_argument('--factors',type=Path)
    parser.add_argument('--registry-input',type=Path)
    parser.add_argument('--output',type=Path,default=ROOT/'spinoff_runs')
    parser.add_argument('--cik',action='append')
    parser.add_argument('--cache-from',type=Path,action='append')
    parser.add_argument('--refresh-latest',action='store_true')
    parser.add_argument('--max-downloads',type=int)
    parser.add_argument('--resume-from',type=Path,action='append',help='Continue validated saved work in a NEW run folder; repeat to merge a tested batch')
    parser.add_argument('--limit-candidates',type=int,help='Process only this many unfinished candidates; save the remaining queue')
    args=parser.parse_args(argv)
    if args.cik:
        try:args.cik=list(dict.fromkeys(str(int(c)) for c in args.cik));assert all(int(c)>0 for c in args.cik)
        except (ValueError,AssertionError):parser.error('--cik must be positive')
    for label,value in [('max-downloads',args.max_downloads),('limit-candidates',args.limit_candidates)]:
        if value is not None and value<1:parser.error('--'+label+' must be positive')
    if args.resume_from and args.registry_input:parser.error('Choose resume or re-score, not both')
    run_day=date.today();asof=run_day;groups=None;sources=args.resume_from or []
    if sources:
        original=json.loads((sources[0]/'run_input.json').read_text())
        saved_start=date.fromisoformat(original['start_date'])
        if args.start_date and args.start_date!=saved_start:parser.error('Resume must keep the original distribution start date')
        args.start_date=saved_start;asof=date.fromisoformat(original['asof']);args.discovery_start=date.fromisoformat(original['discovery_start'])
        groups=json.loads((sources[0]/'candidates.json').read_text())['registrations']
        config=json.loads((sources[0]/'factors.json').read_text())
        if args.factors and json.loads(args.factors.read_text())!=config:parser.error('Resume keeps factors frozen; re-score the final registry to change weights')
    else:
        if not args.start_date:parser.error('Supply a distribution start date or --resume-from')
        config=json.loads((args.factors or Path(__file__).with_name('factors.json')).read_text())
    if args.start_date>run_day or args.discovery_start>run_day:parser.error('Dates must not be in the future')
    validate_factors(config)
    stamp=datetime.now().astimezone().strftime('%Y-%m-%d_%H-%M-%S_%f%z')
    folder=args.output/(stamp+'_'+uuid4().hex[:10]);folder.mkdir(parents=True,exist_ok=False)
    put(folder/'factors.json',config)
    roots=cache_sources([*sources,*(args.cache_from or [])])
    put(folder/'run_input.json',{'start_date':str(args.start_date),'asof':str(asof),'discovery_start':str(args.discovery_start),
        'ciks':args.cik,'cache_from':[str(p) for p in roots],'resume_from':[str(p.resolve()) for p in sources],
        'refresh_latest':args.refresh_latest,'max_downloads':args.max_downloads,'limit_candidates':args.limit_candidates})
    warnings=[];index_day='missing';state=None
    if args.registry_input:
        saved=json.loads(args.registry_input.read_text());registry=saved['names'];index_day=saved.get('edgar_index_date','missing')
        asof=date.fromisoformat(saved.get('asof',run_day.isoformat()));warnings=saved.get('warnings',[])+['Re-scored saved inputs; no refreshed EDGAR or prices.']
    else:
        from dotenv import dotenv_values
        from closing_price import first_close_after,PriceDataError
        if sources:
            state=RunState(folder,groups,str(asof),sources=sources)
            checkpoint=sources[0]/'checkpoint.json'
            state.index_day=json.loads(checkpoint.read_text()).get('edgar_index_date','missing') if checkpoint.exists() else 'missing'
            state.persist_imports()
            print(f'Resume validated {sum(state.complete(c) for c in groups)}/{len(groups)} durable completed candidates; originals are read-only.',flush=True)
        client=SecClient(dotenv_values(ROOT/'.env').get('SEC_USER_AGENT',''),folder/'edgar_cache',cache_from=roots,
                         refresh_latest=args.refresh_latest,max_downloads=args.max_downloads)
        registry,warnings,index_day=collect(args.start_date,asof,args.discovery_start,client,folder,args.cik,state,args.limit_candidates)
        if state is None:
            groups=json.loads((folder/'candidates.json').read_text())['registrations'];state=RunState(folder,groups,str(asof))
        for row in registry:
            day=val(row,'distribution_date');ticker=val(row,'ticker');calendar=val(row,'calendar')
            if drop_reason(row) or not day or day<str(args.start_date) or day>=str(asof) or not row.get('trading_evidence'):continue
            if row.get('first_price'):continue
            if not ticker or not calendar:row['price_error']='Missing regular ticker or exchange calendar.';continue
            try:row['first_price']=first_close_after(ticker,day,calendar_name=calendar)
            except PriceDataError as exc:row['price_error']=str(exc)
            old=state.records.get(row['cik'],{});state.commit(row,old.get('warnings',[]),old.get('status')=='retryable_failed')
        present={r['cik'] for r in registry}
        for cik,registrations in state.candidates.items():
            if cik not in present:registry.append(pending_row(cik,registrations))
        remaining=sum(not state.complete(c) for c in state.candidates)
        warnings.append(f'Candidate coverage: {len(state.candidates)-remaining}/{len(state.candidates)} durably completed; {remaining} pending or retryable failures.')
        put(folder/'run_status.json',{'status':'complete_with_coverage_warnings' if remaining==0 else 'partial_resumable',
             'candidates_total':len(state.candidates),'candidates_completed':len(state.candidates)-remaining,
             'candidates_remaining':remaining,'counts':client.counts,'warnings':warnings})
    warnings.append('Screen as-of date: '+str(asof)+'; weights and window settings are saved in factors.json.')
    put(folder/'registry.json',{'names':registry,'asof':str(asof),'edgar_index_date':index_day,'warnings':warnings})
    result=screen(registry,args.start_date,asof,config);put(folder/'screen.json',result)
    price_dates=sorted({r['first_price']['trading_date'] for r in registry if r.get('first_price',{}).get('trading_date')})
    (folder/'report.md').write_text(render(result,str(run_day),','.join(price_dates) or 'missing',index_day,warnings))
    print('Report: '+str((folder/'report.md').resolve()),flush=True)
    print('Coverage warnings and missing facts remain explicit; this is a screen, not proof of exhaustive coverage.',flush=True)
    return 0


if __name__=='__main__':raise SystemExit(main())
