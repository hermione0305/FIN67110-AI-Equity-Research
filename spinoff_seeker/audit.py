"""Offline structural/source audit and exact saved-input zero-weight comparison."""
import argparse
from collections import Counter
from decimal import Decimal
from functools import lru_cache
import hashlib,json
from pathlib import Path
from .resume import cache_sources,digest
from .seeker import screen,put


def compare_scores(original,changed,factor):
 def rows(result):return {r['cik']:r for key in ('ranked','unranked') for r in result[key] if r.get('scores')}
 a,b=rows(original),rows(changed);failures=[];retained=0;nonzero=0
 if set(a)!=set(b):failures.append('Scored candidate populations differ.')
 for cik,row in a.items():
  if cik not in b:continue
  for key,score in row['scores'].items():
   other=b[cik]['scores'][key]
   if key==factor:
    if other['points']!=0:failures.append(cik+': zeroed factor still has points')
   else:
    retained+=1
    if score['points']!=other['points']:failures.append(cik+': changed retained factor '+key)
    if score['points'] not in (None,0):nonzero+=1
 return {'passed':not failures,'scored_candidates_checked':len(a),'retained_factor_points_checked':retained,
         'retained_nonzero_points_checked':nonzero,'failures':failures,
         'interpretation':'Invariance checked on actual available scores; missing values are not evidence of a nonzero-factor comparison.'}


class SavedSources:
 def __init__(self,folder):
  self.roots=cache_sources([folder]);self.paths={};self.bad_files=[]
  for root in reversed(self.roots):
   for path in (root/'documents').glob('*.json'):
    try:
     row=json.loads(path.read_text());self.paths[row['url']]=path
    except (ValueError,KeyError):self.bad_files.append(str(path))
 @lru_cache(maxsize=16)
 def document(self,url):
  p=self.paths.get(url)
  return json.loads(p.read_text()) if p else None
 @lru_cache(maxsize=16)
 def raw_json(self,url):
  key=hashlib.sha256(url.encode()).hexdigest()
  for root in self.roots:
   p=root/'edgar_cache'/key
   if p.exists():
    try:return json.loads(p.read_text())
    except (ValueError,UnicodeError):continue
  return None
 def check(self,source):
  url=source.get('document','');quote=source.get('quote','');line=source.get('line')
  if not quote or not source.get('section'):return False,'Missing quotation or section.'
  doc=self.document(url)
  if doc and isinstance(line,int):
   lines=doc['text'].splitlines()
   if not 1<=line<=len(lines) or lines[line-1].strip()!=quote.strip():return False,'Saved line/quotation differs.'
   if doc['accession']!=source.get('filing'):return False,'Accession differs.'
   return True,'Saved document line and accession match.'
  data=self.raw_json(url)
  if data is not None:
   if isinstance(data,dict) and 'fields' in data and 'data' in data:
    try:claim=json.loads(quote)
    except ValueError:return False,'Identity quotation is not structured JSON.'
    if claim not in [dict(zip(data['fields'],v)) for v in data['data']]:return False,'SEC identity row not found.'
    return True,'SEC identity row matches.'
   if source.get('section')=='Own EDGAR filing index':
    block=data.get('filings',{}).get('recent',data)
    if source.get('filing') in block.get('accessionNumber',[]):return True,'Own submission index accession matches.'
  return False,'Source could not be independently located in saved evidence.'


def audit_run(folder):
 folder=Path(folder);registry=json.loads((folder/'registry.json').read_text());config=json.loads((folder/'factors.json').read_text())
 inputs=json.loads((folder/'run_input.json').read_text());result=json.loads((folder/'screen.json').read_text());report=(folder/'report.md').read_text()
 from datetime import date
 expected=screen(registry['names'],date.fromisoformat(inputs['start_date']),date.fromisoformat(registry['asof']),config)
 checks={'report_header':report.splitlines()[0].startswith('Run date: ') and ' | Price data date: ' in report.splitlines()[0] and ' | EDGAR index date: ' in report.splitlines()[0],
  'exact_last_line':report.endswith('screens, not recommendations\n'),
  'required_sections':all('## '+x in report for x in ['Ranked names in their window','Unranked names and reasons','Watch list: registered names not yet trading','Dropped names','Coverage and limitations']),
  'scores_recompute_from_saved_inputs':result==expected,'window_days':config['window_days'],
  'factor_sources_recorded':all(f['source']=='Greenblatt, Chapter 3' for f in config['factors'].values())}
 status=json.loads((folder/'run_status.json').read_text()) if (folder/'run_status.json').exists() else {}
 gaps=Counter();quoted_sources=0;source_errors=[];missing=Counter();prices=[]
 saved=SavedSources(folder)
 for row in registry['names']:
  for key,fact in row['facts'].items():
   if not fact or fact.get('value') is None:missing[key]+=1;continue
   if not fact.get('sources'):source_errors.append({'cik':row['cik'],'field':key,'error':'No source'});continue
   for source in fact['sources']:
    sources=[source]+[source[k] for k in ('identity_source','alias_source') if source.get(k)]
    for proof in sources:
     quoted_sources+=1;ok,reason=saved.check(proof)
     if not ok:source_errors.append({'cik':row['cik'],'field':key,'error':reason,'source':proof})
  if row.get('inspection_error'):gaps[row['inspection_error']]+=1
  price=row.get('first_price')
  if price:
   distribution=(row['facts'].get('distribution_date') or {}).get('value')
   good=bool(distribution and price.get('trading_date') and price['trading_date']>distribution and price.get('price_field')=='Close' and price.get('adjusted') is False)
   prices.append({'cik':row['cik'],'date':price.get('trading_date'),'regular_unadjusted_after_distribution':good})
 for row in result['unranked']:
  for reason in row.get('reasons',[]):gaps[reason]+=1
 records=[]
 for p in (folder/'results').glob('*.json'):
  r=json.loads(p.read_text());records.append(r)
  if digest({k:v for k,v in r.items() if k!='sha256'})!=r.get('sha256'):source_errors.append({'file':str(p),'error':'Invalid durable result checksum'})
 return {'checks':checks,'run_status':status,'registry_candidates':len(registry['names']),
  'groups':{k:len(v) for k,v in result.items() if isinstance(v,list)},'source_checks':quoted_sources,
  'source_errors':source_errors,'missing_fact_counts':dict(missing),'coverage_gaps':dict(gaps),'prices':prices,
  'durable_result_records':len(records),'retryable_failures':sum(r.get('status')=='retryable_failed' for r in records),
  'warning_count':len(registry.get('warnings',[])),
  'limits':'Source-location and arithmetic audit only. It does not establish semantic completeness, exhaustive discovery, or resolve missing/ambiguous disclosures.'}


def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('run',type=Path);p.add_argument('--compare',type=Path);p.add_argument('--zero-factor',default='market_cap');args=p.parse_args(argv)
 audit=audit_run(args.run);put(args.run/'audit.json',audit)
 if args.compare:
  a=json.loads((args.run/'registry.json').read_text());b=json.loads((args.compare/'registry.json').read_text())
  comparison=compare_scores(json.loads((args.run/'screen.json').read_text()),json.loads((args.compare/'screen.json').read_text()),args.zero_factor)
  comparison['same_saved_inputs']=digest(a['names'])==digest(b['names']) and a['asof']==b['asof']
  comparison['passed']=comparison['passed'] and comparison['same_saved_inputs'];put(args.compare/'zero_weight_comparison.json',comparison)
  print(json.dumps(comparison,indent=2))
 print(json.dumps({k:v for k,v in audit.items() if k not in {'source_errors','coverage_gaps','prices','run_status'}},indent=2))
 return 0
if __name__=='__main__':raise SystemExit(main())
