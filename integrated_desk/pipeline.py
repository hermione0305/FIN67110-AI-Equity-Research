"""A fixed pipeline join: seeker -> selection -> team -> worksheet -> final report."""
import contextlib,json,re,shutil,sys,time
from datetime import datetime,date,timedelta
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4
from . import parts,worksheet
from .storage import SharedSEC,TeamSEC,put,digest
from .hook import Hook

PROJECT=Path(__file__).resolve().parents[1]
TICKER=re.compile(r'^[A-Z0-9][A-Z0-9.-]{0,14}$')

class PartFailure(RuntimeError):
 def __init__(self,part,error,folder):self.part,self.error,self.folder=part,str(error),Path(folder);super().__init__(part+': '+str(error))

class Tee:
 def __init__(self,*streams):self.streams=streams
 def write(self,text):
  for stream in self.streams:stream.write(text);stream.flush()
  return len(text)
 def flush(self):
  for stream in self.streams:stream.flush()

def compose(root):
 root=Path(root);ledger=json.loads((root/'filings_read.json').read_text()) if (root/'filings_read.json').exists() else {}
 citations=[]
 for acc,row in sorted(ledger.items()):
  if row.get('documents'):
   citations.append(row['form']+' '+acc+' — '+row['documents'][0])
 first='Filings read: '+('; '.join(citations) or 'none')
 evidence_report=root/'team/evidence_report.md'
 if evidence_report.exists():
  from .evidence_report import render
  evidence=evidence_report.read_text(encoding='utf-8')
  if evidence!=render(root):raise ValueError('Evidence report differs from the checked SEC facts')
  banner=('## Client decision status\n\nDraft: manager or verifier findings remain. Any displayed rating is provisional; '
          'the desk has not approved a client recommendation.\n\n')
  return first+'\n\n'+banner+evidence.rstrip()+'\n\n---\n\n'+(root/'worksheet/worksheet.md').read_text()
 if not (root/'team/verified_report.md').exists():return first+'\n\nSpinoff parts: not applicable\n\nNo ranked ticker was available. Agent team and worksheet: not applicable.\n'
 team_status=json.loads((root/'team/run_status.json').read_text(encoding='utf-8')) if (root/'team/run_status.json').exists() else {}
 research_clear=(team_status.get('status')=='passed'
                 and team_status.get('advisor',{}).get('manager_clear') is True
                 and team_status.get('advisor',{}).get('verifier_clear') is True)
 worksheet_path=root/'worksheet/worksheet.json'
 blockers=worksheet.decision_blockers(json.loads(worksheet_path.read_text())) if worksheet_path.exists() else {'worksheet':'No worksheet was saved.'}
 if not (root/'inputs/closing_price.json').is_file():blockers['reference_close']='A dated close receipt was not saved by this run.'
 banner=['## Client decision status','']
 if research_clear:
  banner.append('Automated research checks passed. Human review is still required before client release.')
 else:
  banner.append('The research draft has unresolved review findings. The client recommendation is withheld.')
 if blockers:
  banner+=['','The worksheet also has unresolved decision inputs:']
  banner += [f'- {name.replace("_", " ")}: {reason}' for name,reason in blockers.items()]
 else:
  banner+=['','The worksheet has no recorded valuation blockers. Human sign-off is still required before client release.']
 team=(root/'team/verified_report.md').read_text(encoding='utf-8');_,_,body=team.partition('\n')
 view=(root/'worksheet/worksheet.md').read_text()
 return first+'\n\n'+'\n'.join(banner)+'\n\n---\n\n'+body.rstrip()+'\n\n---\n\n'+view

def public_seed(source,destination):
 """Copy only explicit public data artifacts, never .env or credentials."""
 source=Path(source).resolve();destination=Path(destination);destination.mkdir(parents=True,exist_ok=True)
 names=['company.json','filings.json','companyfacts_raw.json','report.md','facts.json','peers.json','verification_facts.json','quarterly_facts.json','run_status.json','run.json','sec_cache_manifest.json','selected_filings.json','10-Q.html']
 names += [p.name for p in source.glob('*.txt')]+[p.name for p in source.glob('peer_*_companyfacts_raw.json')]
 manifest=source/'sec_cache_manifest.json'
 if manifest.exists():
  for row in json.loads(manifest.read_text()):
   path=(source/row['file']).resolve()
   if not path.is_relative_to(source):raise ValueError('Saved response escapes source input folder')
   names.append(row['file'])
 for name in set(names):
  p=source/name
  if p.is_file():shutil.copyfile(p,destination/name)
 for sub,pattern in [('', 'verification_batch_*_input.json'),('', 'verification_batch_*_output.json'),('semantic_cache','*.json')]:
  for p in (source/sub).glob(pattern):
   target=destination/sub/p.name;target.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(p,target)
 # A verify-only source may omit company.json. Follow public provenance solely
 # during ingestion, then keep the resolved identity inside the common run.
 origin=source
 for _ in range(12):
  if (destination/'company.json').exists():break
  if (origin/'company.json').exists():shutil.copyfile(origin/'company.json',destination/'company.json');break
  info=json.loads((origin/'run.json').read_text()) if (origin/'run.json').exists() else {}
  if not info.get('source_run'):break
  origin=Path(info['source_run'])

class Desk:
 def __init__(self,output=None,*,backend=parts,forbidden=(),key='',ua='',provider='gemini',clock=time.perf_counter):
  if provider not in ('gemini','purdue'):raise ValueError('Unknown model provider')
  self.output=Path(output or PROJECT/'runs/live').resolve();self.backend=backend;self.key=key;self.ua=ua;self.provider=provider;self.clock=clock;self.forbidden=forbidden
  self.root=None;self.timings={};self.order=[]
 def redact(self,message):
  text=str(message)
  for value in self.forbidden:
   if value:text=text.replace(value,'[redacted]')
  return text
 def phase(self,name,operation):
  self.order.append(name);start=self.clock();error=None;result=None
  log=self.root/'logs'/f'{name}.log';log.parent.mkdir(exist_ok=True)
  with log.open('w',encoding='utf-8') as stream,contextlib.redirect_stdout(Tee(sys.stdout,stream)),contextlib.redirect_stderr(Tee(sys.stderr,stream)):
   try:result=operation()
   except Exception as exc:error=self.redact(exc);print(name+' failed: '+error,flush=True)
   elapsed=self.clock()-start;print(f'{name} elapsed seconds: {elapsed:.6f}',flush=True)
  self.timings[name]=elapsed;put(self.root/'timings.json',self.timings)
  try:
   self.hook.scan()
  except Exception as exc:error='output hook: '+self.redact(exc)
  if error:raise PartFailure(name,error,self.root)
  return result
 def rename(self,ticker,stamp):
  target=self.output/(ticker+'_'+stamp)
  if target!=self.root:
   self.root.rename(target);self.root=target;self.shared.relocate(target);self.hook.relocate(target)
 def team_join(self,operation):
  operation()
  # This saved completion artifact is the pipeline join. The worksheet is
  # launched only after it exists and consumes the verified team run it names.
  put(self.root/'team/worksheet_input.json',{'producer':'agent-team completion adapter',
      'verified_report':'evidence_report.md' if (self.root/'team/evidence_report.md').exists() else 'verified_report.md','facts':'facts.json',
      'rules':json.loads((self.root/'inputs/worksheet_rules.json').read_text()),
      'spinoff':json.loads((self.root/'inputs/spinoff.json').read_text())})
  return self.root/'team/worksheet_input.json'
 def finish(self,status):
  run_status = {'status': status, 'order': self.order, 'ticker': self.ticker,
                'client_view': 'withheld',
                'client_view_reason': 'The desk records automated checks only. Human review and sign-off are required before client release.',
                'client_recommendation_status':'withheld',
                'client_recommendation_reason':'Research checks or worksheet decision inputs remain unresolved.'}
  team_status_path=self.root/'team/run_status.json'
  team_status=json.loads(team_status_path.read_text()) if team_status_path.is_file() else {}
  research_clear=(status=='completed' and team_status.get('status')=='passed'
                  and team_status.get('advisor',{}).get('manager_clear') is True
                  and team_status.get('advisor',{}).get('verifier_clear') is True)
  run_status['research_report_status']='passed_automated_checks_pending_human_review' if research_clear else 'needs_review'
  worksheet_path = self.root / 'worksheet/worksheet.json'
  if worksheet_path.is_file():
   blockers = worksheet.decision_blockers(json.loads(worksheet_path.read_text()))
   if not (self.root / 'inputs/closing_price.json').is_file():
    blockers['reference_close'] = 'A dated close receipt was not saved by this run.'
   run_status['decision_blockers'] = blockers
   run_status['client_recommendation_status']=(
    'eligible_for_human_review' if research_clear and not blockers else 'withheld')
   if not research_clear:
    run_status['client_recommendation_reason']='Manager or Verifier checks are not clear; see team/review_final.json and team/run_status.json.'
   elif blockers:
    run_status['client_recommendation_reason']='The worksheet has unresolved valuation or reference-price inputs; see decision_blockers.'
   else:
    run_status['client_recommendation_reason']='All automated gates are clear; independent human sign-off is still required.'
  put(self.root/'status.json',run_status)
  self.hook.scan()
  files={p.relative_to(self.root).as_posix():digest(p) for p in self.root.rglob('*') if p.is_file() and '.desk_audit' not in p.relative_to(self.root).parts and p.name!='manifest.json'}
  put(self.root/'manifest.json',{'format':1,'ticker':self.ticker,'artifacts':files,'final_sha256':digest(self.root/'final_report.md'),'status':status})
  self.hook.scan();print('Run status: '+status,flush=True);print('Run folder: '+str(self.root.resolve()),flush=True);print('Final report: '+str((self.root/'final_report.md').resolve()),flush=True)
  return self.root
 def execute(self,target,*,mode='auto',price=None,registry=None,team_run=None,reuse=None,start=None,discovery_start=date(1994,1,1),worksheet_source=None,reviewed_worksheet=None,archive_cache_from=(),price_cutoff=None,price_calendar="NYSE",live_sec=False,peers=(),fetch_crosschecks=False,financial_datasets_api_key='',lseg_app_key=''):
  started=datetime.now().astimezone();stamp=started.strftime('%Y-%m-%d_%H-%M-%S_%f%z')+'_'+uuid4().hex[:10]
  screen=target.lower()=='screen';self.ticker=None if screen else target.upper()
  if not screen and not TICKER.fullmatch(self.ticker):raise ValueError('Invalid ticker')
  if live_sec and (screen or team_run or reuse):raise ValueError('Live EDGAR requires a fresh run on one ticker without a local packet')
  self.output.mkdir(exist_ok=True,parents=True);self.root=self.output/(('SCREEN' if screen else self.ticker)+'_'+stamp);self.root.mkdir()
  self.hook=Hook(self.root,self.forbidden);self.shared=SharedSEC(self.root,user_agent=self.ua,offline=bool(team_run),archive_runs=archive_cache_from,
                        discover_archives=not team_run)
  try:
   def ingest():
    nonlocal price
    if price_cutoff is not None:
     from closing_price import read_close
     receipt=read_close(self.ticker,price_cutoff,calendar_name=price_calendar)
     put(self.root/'inputs/closing_price.json',receipt)
     price=float(receipt['close'])
    desk_input={'target':target,'ticker':self.ticker,'started_at':started.isoformat(),'mode':mode,'price':price,'peers':list(peers),'model_provider':self.provider,
                'include_checked_release':True,'include_revenue_period_comparison':True,'show_provisional_report':True,
                'omit_unresolved_placeholders':True,'include_dated_release_highlights':True}
    if fetch_crosschecks:
     from .provider_sources import fetch_provider_inputs
     manifest,selected_close=fetch_provider_inputs(self.root,self.ticker,fds_key=financial_datasets_api_key,lseg_app_key=lseg_app_key,save_close_receipt=price is None)
     desk_input['provider_sources_manifest']='inputs/provider_sources/manifest.json'
     lseg_price_used=False
     if price is None and selected_close:
      price=float(selected_close['close']);desk_input['price']=price;lseg_price_used=True
     desk_input['price_source']='LSEG Workspace' if lseg_price_used else ('Stock Analysis' if price_cutoff is not None else ('user supplied' if price is not None else None))
    put(self.root/'inputs/desk_input.json',desk_input)
    shutil.copyfile(PROJECT/'worksheet_rules.json',self.root/'inputs/worksheet_rules.json')
    shutil.copyfile(PROJECT/'spinoff_seeker/factors.json',self.root/'inputs/factors.json')
    if worksheet_source:
     from .reviewed import ingest
     ingest(self.root,worksheet_source,reviewed_worksheet,self.ticker)
    if team_run:public_seed(team_run,self.root/'inputs/team_seed')
    if self.ticker and not team_run:load_sec_inputs()
   def load_sec_inputs():
    source=Path(reuse).expanduser() if reuse else PROJECT/'sec_inputs'/self.ticker
    if live_sec or (not reuse and not source.exists()):
     from equity_desk import SEC,resolve
     print(f'Looking up {self.ticker} in SEC EDGAR',flush=True)
     identity=resolve(TeamSEC(self.shared).json(f'{SEC}/files/company_tickers.json'),self.ticker)
     put(self.root/'inputs/sec_seed/company.json',identity)
     input_path=self.root/'inputs/desk_input.json'
     desk_input=json.loads(input_path.read_text())
     desk_input['sec_source']='live_edgar'
     put(input_path,desk_input)
     return
    if not source.is_dir():
     raise ValueError(f'Local SEC packet missing for {self.ticker}: {source}.')
    from sec_reuse import seed
    required=('company.json','filings.json','companyfacts_raw.json')
    missing=[name for name in required if not (source/name).is_file()]
    if missing:raise ValueError(f'Local SEC packet for {self.ticker} is missing: '+', '.join(missing))
    client=SimpleNamespace(cache={})
    seed(client,source,self.ticker)
    for url,response in client.cache.items():
     self.shared.seed(url,response.content,'local SEC packet')
    put(self.root/'inputs/sec_seed/company.json',json.loads((source/'company.json').read_text()))
   self.phase('Inputs',ingest)
   if screen:
    asof=started.date();factors=json.loads((self.root/'inputs/factors.json').read_text());start=start if registry else (start or asof-timedelta(days=factors['window_days']))
    registry=registry or self.backend.latest_registry(PROJECT)
    if not registry:raise ValueError('Screen requires a saved registry. Supply --registry PATH.')
    row=self.phase('Seeker',lambda:self.backend.saved_seeker(self.root,registry,start,asof,factors))
    def select():
     if row is None:return None
     ticker=str((row.get('facts',{}).get('ticker') or {}).get('value','')).upper()
     if not TICKER.fullmatch(ticker):raise ValueError('Top ranked seeker result has no usable ticker')
     self.rename(ticker,stamp);self.ticker=ticker;return ticker
    self.phase('Selection',select)
    skill_asof=json.loads((self.root/'seeker/run_status.json').read_text()).get('asof',str(asof))
    if self.ticker:self.phase('SEC inputs',load_sec_inputs)
   else:
    source=Path(registry) if registry else self.backend.latest_registry(PROJECT)
    identity=next((self.root/'inputs'/name/'company.json' for name in ('team_seed','sec_seed') if (self.root/'inputs'/name/'company.json').exists()),None)
    cik=json.loads(identity.read_text()).get('cik') if identity else None
    row=self.phase('Registry',lambda:self.backend.candidate(source,self.ticker,cik=cik))
    skill_asof='unavailable'
    if source:
     meta=source.parent/'run_input.json'
     if meta.exists():skill_asof=json.loads(meta.read_text()).get('asof','unavailable')
     from spinoff_seeker.resume import cache_sources
     self.shared.saved_roots=[p/'edgar_cache' for p in cache_sources([source.parent]) if (p/'edgar_cache').exists()]
   def skill():
    self.backend.skill_output(self.root,row,skill_asof)
    if row:
     for fact in row.get('facts',{}).values():
      for proof in (fact or {}).get('sources',[]):
       if proof.get('document','').startswith('https://www.sec.gov/Archives/'):
        self.shared.note(proof['document'],'saved seeker registry excerpt',proof.get('form'))
   self.phase('Skill',skill)
   if row is None:print('Spinoff parts: not applicable',flush=True)
   if screen and self.ticker is None:
    self.phase('Final',lambda:(self.root/'final_report.md').write_text(compose(self.root)));return self.finish('empty_screen')
   if team_run:joined=self.phase('Team',lambda:self.team_join(lambda:self.backend.import_team(self.root,self.root/'inputs/team_seed',self.shared,self.ticker)))
   else:
    def run_team():
     args=(self.root,self.shared,self.ticker,mode,price,self.key)
     return self.team_join(lambda:self.backend.team(*args) if self.provider=='gemini' else self.backend.team(*args,provider=self.provider))
    joined=self.phase('Team',run_team)
   self.phase('Worksheet',lambda:worksheet.run(joined))
   self.phase('Final',lambda:(self.root/'final_report.md').write_text(compose(self.root)))
   return self.finish('completed_with_limitations' if (self.root/'team/evidence_report.md').exists() else 'completed')
  except Exception as exc:
   failure=exc if isinstance(exc,PartFailure) else PartFailure('Desk',self.redact(exc),self.root)
   put(self.root/'status.json',{'status':'failed','part':failure.part,'error':failure.error,'client_view':'withheld','order':self.order})
   try:self.hook.scan()
   except Exception:pass
   raise failure

 def replay(self,source,*,revalue=False):
  """No SEC, model or tokenizer fetches. Rebuild the view from sealed inputs."""
  from unittest.mock import patch
  source=Path(source).resolve();manifest=json.loads((source/'manifest.json').read_text())
  if manifest['status'] not in ('completed','completed_with_limitations','empty_screen'):raise ValueError('Only a completed desk or an empty-screen result can be replayed')
  for name,sha in manifest['artifacts'].items():
   p=(source/name).resolve()
   if not p.is_relative_to(source) or not p.is_file() or digest(p)!=sha:raise ValueError('Replay input changed or missing: '+name)
  now=datetime.now().astimezone().strftime('%Y-%m-%d_%H-%M-%S_%f%z')+'_'+uuid4().hex[:10]
  self.ticker=manifest['ticker'];self.output.mkdir(exist_ok=True,parents=True);self.root=self.output/((self.ticker or 'SCREEN')+'_'+now);self.root.mkdir()
  self.shared=SharedSEC(self.root,offline=True);self.hook=Hook(self.root,self.forbidden)
  try:
   with patch('socket.socket.connect',side_effect=RuntimeError('Offline replay forbids network access')),patch('socket.create_connection',side_effect=RuntimeError('Offline replay forbids network access')):
    def ingest():
     for name in manifest['artifacts']:
      if name.startswith(('team/','worksheet/','logs/')) or name in ('status.json','timings.json','final_report.md'):continue
      target=self.root/name;target.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(source/name,target)
     if revalue and manifest['status']!='empty_screen':
      desk_path=self.root/'inputs/desk_input.json'
      desk_input=json.loads(desk_path.read_text(encoding='utf-8'))
      desk_input['show_provisional_report']=True
      desk_input['omit_unresolved_placeholders']=True
      desk_input['include_dated_release_highlights']=True
      put(desk_path,desk_input)
      rules_path=self.root/'inputs/worksheet_rules.json'
      rules=json.loads(rules_path.read_text(encoding='utf-8'))
      rules['decision_valuation']=json.loads((PROJECT/'worksheet_rules.json').read_text(encoding='utf-8'))['decision_valuation']
      put(rules_path,rules)
     self.shared=SharedSEC(self.root,offline=True)
    self.phase('Inputs',ingest)
    if manifest['status']=='completed':
     joined=self.phase('Team',lambda:self.team_join(lambda:self.backend.import_team(self.root,source/'team',self.shared,self.ticker)))
    elif manifest['status']=='completed_with_limitations':
     def rebuild_evidence():
      from .evidence_report import render
      team=self.root/'team';team.mkdir()
      for filename in ('company.json','companyfacts_raw.json','facts.json','run_status.json','verification_facts.json',
                       'selected_filings.json','verified_report.md','verifier_output.json','peers.json','10-Q.html',
                       'earnings_release_99_1.txt','quarterly_facts.json','investment_advisor.json'):
       rel='team/'+filename
       if rel in manifest['artifacts']:shutil.copyfile(source/rel,team/filename)
      (team/'evidence_report.md').write_text(render(self.root),encoding='utf-8')
     joined=self.phase('Team',lambda:self.team_join(rebuild_evidence))
    if manifest['status']!='empty_screen':
     self.phase('Worksheet',lambda:worksheet.run(joined))
    self.phase('Final',lambda:(self.root/'final_report.md').write_text(compose(self.root)))
    if not revalue and digest(self.root/'final_report.md')!=manifest['final_sha256']:raise ValueError('Offline replay final report differs from the saved report')
    return self.finish(manifest['status'])
  except Exception as exc:
   failure=exc if isinstance(exc,PartFailure) else PartFailure('Replay',self.redact(exc),self.root)
   put(self.root/'status.json',{'status':'failed','part':failure.part,'error':failure.error,'client_view':'withheld'});self.hook.scan();raise failure
