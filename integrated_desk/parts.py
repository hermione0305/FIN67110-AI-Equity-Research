"""Adapters for existing components. The orchestrator, never a model, orders them."""
import json,shutil
from datetime import date,timedelta
from pathlib import Path
from types import SimpleNamespace
from .storage import put,TeamSEC,SeekerSEC,digest,iter_names

def latest_registry(project):
 roots=Path(project)/'spinoff_runs'
 paths=list(roots.glob('*/registry.json'))+list(roots.glob('*/*/*/registry.json'))
 paths=[p for p in paths if (p.parent/'run_status.json').exists()]
 return max(paths,key=lambda p:p.stat().st_mtime) if paths else None

def candidate(path,ticker,cik=None):
 if not path:return None
 if cik:
  receipt=Path(path).parent/'results'/(str(int(cik))+'.json')
  if receipt.exists():
   record=json.loads(receipt.read_text())
   from spinoff_seeker.resume import digest as receipt_digest
   if receipt_digest({k:v for k,v in record.items() if k!='sha256'})!=record.get('sha256'):raise ValueError('Saved seeker candidate checksum mismatch')
   row=record['row']
   if str((row.get('facts',{}).get('ticker') or {}).get('value','')).upper()!=ticker.upper():return None
   return row
 matches=[]
 for row in iter_names(path):
  if str((row.get('facts',{}).get('ticker') or {}).get('value','')).upper()==ticker.upper():matches.append(row)
 if len(matches)>1:raise ValueError('Saved seeker registry has ambiguous ticker matches')
 return matches[0] if matches else None

def seeker(root,shared,start,asof,discovery_start,rules):
 from spinoff_seeker.seeker import collect,screen,render,drop_reason,val
 from spinoff_seeker.resume import RunState
 from closing_price import first_close_after,PriceDataError
 folder=Path(root)/'seeker';folder.mkdir(exist_ok=True)
 client=SeekerSEC(shared)
 registry,warnings,index_day=collect(start,asof,discovery_start,client,folder)
 groups=json.loads((folder/'candidates.json').read_text())['registrations'];state=RunState(folder,groups,str(asof))
 for row in registry:
  day=val(row,'distribution_date');ticker=val(row,'ticker');calendar=val(row,'calendar')
  if drop_reason(row) or not day or day<str(start) or day>=str(asof) or not row.get('trading_evidence'):continue
  if row.get('first_price'):continue
  if not ticker or not calendar:row['price_error']='Missing regular ticker or calendar.';continue
  try:row['first_price']=first_close_after(ticker,day,calendar_name=calendar)
  except PriceDataError as exc:row['price_error']=str(exc)
  old=state.records.get(row['cik'],{});state.commit(row,old.get('warnings',[]),old.get('status')=='retryable_failed')
 metadata={'names':registry,'asof':str(asof),'edgar_index_date':index_day,'warnings':warnings}
 # json.dump streams the registry instead of materializing its formatted text.
 with (folder/'registry.json').open('w') as f:json.dump(metadata,f,ensure_ascii=False,indent=2)
 result=screen(registry,start,asof,rules);put(folder/'screen.json',result);put(folder/'factors.json',rules)
 price_dates=sorted({r['first_price']['trading_date'] for r in registry if r.get('first_price',{}).get('trading_date')})
 (folder/'report.md').write_text(render(result,str(asof),','.join(price_dates) or 'missing',index_day,warnings))
 remaining=sum(not state.complete(c) for c in groups)
 put(folder/'run_status.json',{'candidates_total':len(groups),'candidates_remaining':remaining,'counts':client.counts,'warnings':warnings})
 if remaining:raise ValueError(f'Seeker coverage incomplete: {remaining} unfinished or transiently failed candidates; see seeker/run_status.json')
 # The saved report and screen.json are generated together. Selection consumes
 # its ranked rows only, not a model interpretation of the Markdown.
 return result['ranked'][0] if result['ranked'] else None

def skill_output(root,row,asof):
 root=Path(root);put(root/'inputs/spinoff.json',row)
 lines=['Seeker skill output. Values below are copied from saved Python output; never recompute them.',
        'Spinoff parts: '+('not applicable' if row is None else 'applicable')]
 if row:
  lines+=['Stage: '+str(row.get('stage','unavailable'))]
  for key in ('parent_name','parent_cik','distribution_ratio','record_date','distribution_date','shares_at_separation','insider_percent','equity_awards'):
   fact=row.get('facts',{}).get(key);value=fact.get('value') if fact else None
   lines.append(f'{key} as of {asof}: '+('unavailable' if value is None else str(value)))
   for source in (fact or {}).get('sources',[]):lines.append('Source: '+str(source.get('filing'))+'; '+str(source.get('section'))+'; '+str(source.get('document')))
  for key,score in row.get('scores',{}).items():lines.append(f'{key} points as of {asof}: {score["points"]}; copied from the seeker, not recomputed by a role.')
 folder=root/'skill';folder.mkdir(exist_ok=True);(folder/'seeker_output.txt').write_text('\n'.join(lines)+'\n')

def record_team_filings(shared,folder):
 folder=Path(folder)
 aux=json.loads((folder/'verification_facts.json').read_text()) if (folder/'verification_facts.json').exists() else {}
 facts=json.loads((folder/'facts.json').read_text());cik=facts['cik']
 for document,acc in aux.get('documents',{}).items():
  if (folder/(document+'.txt')).exists() and not str(acc).startswith('skill:'):
   url=f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace("-","")}/{acc}-index.html'
   form='8-K' if document=='earnings_release_99_1' else next((f for f in ('10-K','10-Q','8-K') if document.startswith(f)),document)
   shared.filing(acc,form,cik,'team',url)
 for concept in facts.get('concepts',{}).values():
  for key in facts.get('period_keys',('current','prior')):
   row=concept.get(key)
   if row:shared.filing(row['accn'],row.get('form'),cik,'saved XBRL facts',row.get('filing_url'))

def import_team(root,source,shared,ticker):
 """Verify a saved team result from identical cached semantic packets, offline."""
 from desk_verifier import Verifier
 source=Path(source).resolve();status=json.loads((source/'run_status.json').read_text())
 if status['status']!='passed' or not status.get('semantic_completed'):raise ValueError('Saved team run is not a completed passing verification')
 folder=Path(root)/'team';folder.mkdir(exist_ok=True)
 for name in ['report.md','facts.json','verification_facts.json','quarterly_facts.json','companyfacts_raw.json','peers.json','selected_filings.json','10-Q.html']+[p.name for p in source.glob('*.txt')]+[p.name for p in source.glob('peer_*_companyfacts_raw.json')]:
  if (source/name).is_file():shutil.copyfile(source/name,folder/name)
 # Resolve metadata only, not filings or models. Verify-only runs retain their
 # source_run pointer, so their originating ticker can be checked explicitly.
 origin=source
 for _ in range(12):
  company=origin/'company.json'
  if company.exists():
   identity=json.loads(company.read_text())
   if identity['ticker'].upper()!=ticker:raise ValueError('Imported team run belongs to another ticker')
   shutil.copyfile(company,folder/'company.json');break
  meta=json.loads((origin/'run.json').read_text())
  if not meta.get('source_run'):raise ValueError('Cannot establish saved team ticker identity')
  origin=Path(meta['source_run'])
 else:raise ValueError('Saved team metadata chain is too long')
 cache=folder/'semantic_cache';cache.mkdir(exist_ok=True)
 pairs=list(source.glob('verification_batch_*_input.json'))+list((source/'semantic_cache').glob('*_input.json'))
 for i,path in enumerate(pairs):
  output=path.with_name(path.name.replace('_input.json','_output.json'))
  if output.exists():shutil.copyfile(path,cache/f'saved_{i:04}_input.json');shutil.copyfile(output,cache/f'saved_{i:04}_output.json')
 class OfflineCalls:
  counts={};outcomes={}
  def call(self,*args,**kwargs):raise ValueError('Saved semantic verification packet is unavailable; offline import never calls a model')
 result=Verifier(folder,OfflineCalls(),offline=True).run()
 put(folder/'run_status.json',{'status':result['status'],'number_count':result['number_count'],'semantic_completed':result['semantic_completed'],'unresolved_numbers':result['unresolved_count'],'source_run':str(source)})
 if result['status']!='passed':raise ValueError('Saved team verification cannot be reproduced offline: '+str(result.get('semantic_error')))
 record_team_filings(shared,folder)

def team(root,shared,ticker,mode,price,key,*,provider='gemini'):
 from equity_desk import DATA,Desk,resolve,filing_history,select_filings
 folder=Path(root)/'team';folder.mkdir(exist_ok=True);client=TeamSEC(shared)
 identity=resolve(client.json('https://www.sec.gov/files/company_tickers.json'),ticker)
 cik=identity['cik']
 rows=filing_history(client,cik)
 selected_mode=mode
 if mode=='auto':
  selected_mode='annual' if any(row['form']=='10-K' for row in rows) else 'quarterly'
 selected=select_filings(client,cik,rows,selected_mode)
 run_input=json.loads((Path(root)/'inputs/desk_input.json').read_text())
 peers=run_input.get('peers',[])
 for filing in selected.values():
  client.get(filing['primary_url'])
 earnings=selected.get('8-K')
 if selected_mode=='annual' and not earnings:
  raise ValueError('The selected annual run has no latest Item 2.02 8-K.')
 if earnings:
  exhibit=earnings.get('release_url')
  if not exhibit:
   if selected_mode=='annual':raise ValueError('The selected 8-K index is missing Exhibit 99.1.')
  else:client.get(exhibit)
 client.json(f'{DATA}/api/xbrl/companyfacts/CIK{cik}.json')
 if not key or key=='paste-here':
  from purdue_api import GEMINI_KEY_ERROR
  raise ValueError(GEMINI_KEY_ERROR if provider=='gemini' else 'Set API_KEY in the local .env for Purdue GenAI Studio.')
 from desk_flow import Runtime,EquityTeamFlow
 from team_runtime import SingleCalls
 def factory(args):
  args.check_draft_numbers=True
  desk=Desk(client,args);desk._folder=folder;desk._company=identity
  desk.stamp=json.loads((Path(root)/'inputs/desk_input.json').read_text())['started_at']
  desk.args.skill_output=Path(root)/'skill/seeker_output.txt'
  put(folder/'company.json',identity);put(folder/'run.json',{'ticker':ticker,'mode':selected_mode,'run_time':desk.stamp,'price_USD':price,'peers':peers})
  return desk
 flow=EquityTeamFlow(Runtime(key,client,desk_factory=factory,
                             calls_factory=lambda path: SingleCalls(key,path,gemini=provider=='gemini')))
 flow.kickoff(inputs={'ticker':ticker,'mode':selected_mode,'price':price,'peers':peers})
 status=flow.state.outputs['Run Status'];record_team_filings(shared,folder)
 complete_team_report(root,status)
 if peers and selected_mode=='annual':
  save_peer_closes(root,run_input['started_at'])

def save_peer_closes(root,cutoff):
  from closing_price import PriceDataError, read_close
  folder=Path(root)/'team'
  if not (folder/'peers.json').is_file():
   return
  receipts={}
  for symbol, peer in json.loads((folder/'peers.json').read_text(encoding='utf-8')).items():
   if 'facts' not in peer:
    continue
   try:
    try:
     receipts[symbol]=read_close(symbol,cutoff)
    except PriceDataError as error:
     if 'requires --calendar NASDAQ' not in str(error):
      raise
     receipts[symbol]=read_close(symbol,cutoff,calendar_name='NASDAQ')
   except PriceDataError as error:
    print(f'Comparable close unavailable for {symbol}: {error}',flush=True)
  put(Path(root)/'inputs/peer_closes.json',receipts)

def complete_team_report(root,status):
 folder=Path(root)/'team'
 if status['status']!='passed':
  message='Agent team '+status['status']+': '+('; '.join(status.get('errors',[])) or 'Manager or Verifier findings remain; see team/run_status.json')
  if (Path(root)/'inputs/lab07/reviewed.md').exists() or not (folder/'verifier_output.json').is_file():
   raise ValueError(message)
  from .evidence_report import render
  try:
   report=render(root)
  except (ValueError, OSError, KeyError) as error:
   raise ValueError(f'{message}. Evidence summary unavailable: {error}') from error
  (folder/'evidence_report.md').write_text(report,encoding='utf-8')
  print('Research draft requires review. Writing the report with review findings.',flush=True)

def saved_seeker(root,source,start,asof,rules):
 """Re-score saved evidence only; spool large non-ranked groups on disk."""
 from contextlib import ExitStack
 from spinoff_seeker.seeker import screen,render
 source=Path(source).expanduser().resolve();folder=Path(root)/'seeker';folder.mkdir(exist_ok=True)
 snapshot=folder/'registry.json';shutil.copyfile(source,snapshot)
 metadata={};count=0
 for _ in iter_names(snapshot,metadata):count+=1
 saved_asof=date.fromisoformat(metadata.get('asof',str(asof)))
 # Match seeker's saved-input semantics: preserve its evidence as-of date.
 # The pipeline's default start is a window-length lookback; explicit start
 # remains authoritative (supplied separately by the caller).
 asof=saved_asof
 if start is None:start=asof-timedelta(days=rules['window_days'])
 warnings=list(metadata.get('warnings',[]))+['Re-scored saved registry; no refreshed EDGAR, models or prices. Missing evidence remains missing.']
 index_day=metadata.get('edgar_index_date','missing')
 keys=['ranked','unranked','watch','dropped','outside_window','excluded_before_start']
 pool=[];dates=set();counts={key:0 for key in keys}
 with ExitStack() as stack:
  files={key:stack.enter_context((folder/(key+'.jsonl')).open('w')) for key in keys}
  def save(key,row):
   files[key].write(json.dumps(row,ensure_ascii=False,allow_nan=False)+'\n');counts[key]+=1
  for i,row in enumerate(iter_names(snapshot),1):
   if (row.get('first_price') or {}).get('trading_date'):dates.add(row['first_price']['trading_date'])
   single=screen([row],start,asof,rules)
   # Cohort scoring must happen jointly, including rows with missing factors.
   scored=single['ranked']+single['unranked']
   if any('scores' in r for r in scored):pool.append(row)
   else:
    for key in keys:
     for result in single[key]:save(key,result)
   if i%250==0:print(f'Saved registry: {i}/{count} candidates; downloads=0; SEC scans=0',flush=True)
  ranked=screen(pool,start,asof,rules)
  for key in keys:
   for row in ranked[key]:save(key,row)
 # Stream screen.json and Markdown so full filing quotations are retained even
 # for a market-wide registry. No evidence is silently shortened.
 put(folder/'screen.json',{'ranked':ranked['ranked'],'settings':{'window_days':rules['window_days']},'groups':{key:{'count':counts[key],'file':key+'.jsonl'} for key in keys}})
 empty={key:[] for key in keys};empty['settings']={'window_days':rules['window_days']}
 titles=[('Ranked names in their window','ranked'),('Unranked names and reasons','unranked'),('Watch list: registered names not yet trading','watch'),('Dropped names','dropped'),('Outside the window','outside_window')]
 rendered=render(empty,str(asof),','.join(sorted(dates)) or 'missing',index_day,warnings)
 with (folder/'report.md').open('w') as report:
  report.write(rendered.split('## Ranked names in their window')[0])
  for title,key in titles:
   report.write('## '+title+'\n\n')
   if not counts[key]:report.write('None identified.\n\n')
   with (folder/(key+'.jsonl')).open() as rows:
    for line in rows:
     one=dict(empty);one[key]=[json.loads(line)]
     fragment=render(one,str(asof),'missing',index_day,[]).split('## '+title+'\n\n',1)[1].split('\n## ',1)[0]
     report.write(fragment.rstrip()+'\n\n')
  report.write('## Coverage and limitations'+rendered.split('## Coverage and limitations',1)[1])
 put(folder/'factors.json',rules)
 put(folder/'run_status.json',{'mode':'saved_registry','source':str(source),'source_sha256':digest(snapshot),'asof':str(asof),'start_date':str(start),'candidates_total':count,'groups':counts,'downloads':0,'sec_scans':0,'warnings':warnings})
 print(f'Saved registry: {count}/{count} candidates; ranked={counts["ranked"]}; downloads=0; SEC scans=0',flush=True)
 return ranked['ranked'][0] if ranked['ranked'] else None
