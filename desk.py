"""Unified desk CLI. A model never selects a pipeline transition."""
import argparse,json,math,sys,time
import os
from datetime import date
from pathlib import Path
from integrated_desk.pipeline import Desk,PartFailure,PROJECT

def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('target',nargs='?',help='Ticker or screen')
 p.add_argument('--replay',type=Path,help='Replay a sealed desk run with no network or model calls')
 p.add_argument('--revalue',action='store_true',help='With --replay, apply current decision valuation rules to saved evidence')
 p.add_argument('--verify-only',type=Path,help='Run a fresh Verifier review of a saved draft using its original evidence')
 p.add_argument('--report',type=Path,help='With --verify-only, review this revised draft against the saved evidence')
 p.add_argument('--mode',choices=['auto','annual','quarterly'],default='auto')
 p.add_argument('--provider',choices=['gemini','purdue'],default='gemini',help='Select the model provider explicitly; no fallback is used')
 p.add_argument('--purdue-env-file',type=Path,help='Read Purdue API_KEY from a separate local .env file')
 p.add_argument('--fetch-crosschecks',action='store_true',help='Fetch Financial Datasets fundamentals/prices and LSEG close into the run folder; SEC remains claim authority')
 p.add_argument('--source-env-file',type=Path,help='Read Financial Datasets, LSEG and SEC credentials from this local .env')
 p.add_argument('--peers',nargs='+',default=[],help='Comparable US tickers, separated by spaces or commas')
 prices=p.add_mutually_exclusive_group()
 prices.add_argument('--price',type=float,help='Use an externally verified closing price in USD')
 prices.add_argument('--price-cutoff',help='Fetch the last regular close before this ISO timestamp with offset')
 p.add_argument('--price-calendar',choices=['NYSE','NASDAQ'],default='NYSE')
 p.add_argument('--output',type=Path)
 p.add_argument('--env-file',type=Path,help='Read credentials from an existing private .env file (default: project .env)')
 p.add_argument('--registry',type=Path);p.add_argument('--team-run',type=Path,help='Import an already verified saved team run, without model or SEC requests')
 p.add_argument('--worksheet-source',type=Path,help='Saved Lab 07 evidence directory');p.add_argument('--reviewed-worksheet',type=Path,help='Reviewed Lab 07 Markdown to carry unchanged')
 p.add_argument('--archive-cache-from',type=Path,action='append',default=[],help='Also check this earlier run for archived filings; sibling runs are checked automatically')
 sec_inputs=p.add_mutually_exclusive_group()
 sec_inputs.add_argument('--reuse-sec-inputs',type=Path,help='Seed a run from a specific local SEC packet')
 sec_inputs.add_argument('--live-sec',action='store_true',help='Skip any local SEC packet and look up one ticker in EDGAR')
 p.add_argument('--start-date',type=date.fromisoformat)
 p.add_argument('--discovery-start',type=date.fromisoformat,default=date(1994,1,1));a=p.parse_args(argv)
 if sum(value is not None for value in (a.target,a.replay,a.verify_only))!=1:
  p.error('Supply one ticker/screen, --replay SAVED_DESK_RUN, or --verify-only SAVED_DESK_RUN')
 if a.report and not a.verify_only:p.error('--report requires --verify-only')
 if a.revalue and not a.replay:p.error('--revalue requires --replay')
 from integrated_desk.pipeline import TICKER
 peers=list(dict.fromkeys(symbol.upper() for item in a.peers for symbol in item.replace(',',' ').split()))
 if peers and (not a.target or a.target.lower()=='screen' or a.team_run
               or any(not TICKER.fullmatch(symbol) or symbol==a.target.upper() for symbol in peers)):
  p.error('--peers requires a fresh single-ticker run and valid peer symbols distinct from the subject')
 if a.verify_only and (a.mode!='auto' or a.worksheet_source or a.reviewed_worksheet or a.team_run or
                       a.reuse_sec_inputs or a.archive_cache_from or a.registry or a.price is not None or a.fetch_crosschecks or
                       a.price_cutoff or a.live_sec or a.start_date):
  p.error('--verify-only uses saved filing evidence and does not accept live run options')
 if a.price is not None and (not math.isfinite(a.price) or a.price<=0):p.error('--price must be finite and positive')
 if a.price_cutoff:
  from closing_price import parse_cutoff
  try:a.price_cutoff=parse_cutoff(a.price_cutoff)
  except ValueError as e:p.error(str(e))
  if not a.target or a.target.lower()=='screen' or a.team_run:
   p.error('--price-cutoff requires a fresh desk run on one ticker')
 if bool(a.worksheet_source)!=bool(a.reviewed_worksheet):p.error('Supply both --worksheet-source and --reviewed-worksheet')
 if a.live_sec and (not a.target or a.target.lower()=='screen' or a.team_run):p.error('--live-sec requires a fresh desk run on one ticker')
 if a.replay and (a.worksheet_source or a.reviewed_worksheet or a.team_run or a.reuse_sec_inputs or a.archive_cache_from or a.registry or a.env_file or a.price is not None):p.error('Offline replay uses its frozen saved inputs')
 if a.target and a.target.lower()=='screen' and a.team_run:p.error('screen selects a fresh ticker and cannot import an unrelated team run')
 start=time.perf_counter();key='';ua='';fds_key='';lseg_app_key=''
 if not a.replay and not a.team_run:
  from dotenv import dotenv_values
  env_file=a.env_file.expanduser() if a.env_file else PROJECT/'.env'
  if a.env_file and not env_file.is_file():p.error('--env-file must point to an existing file')
  from purdue_api import google_key
  config=dotenv_values(env_file);key=google_key(config)
  if a.provider=='purdue':
   purdue_env=a.purdue_env_file.expanduser() if a.purdue_env_file else env_file
   if a.purdue_env_file and not purdue_env.is_file():p.error('--purdue-env-file must point to an existing file')
   purdue_config=dotenv_values(purdue_env)
   key=(purdue_config.get('API_KEY') or os.environ.get('API_KEY') or '').strip()
   if not key or key=='paste-here':p.error('Set API_KEY in the selected .env for Purdue GenAI Studio.')
  elif not key:
   from purdue_api import GEMINI_KEY_ERROR
   p.error(GEMINI_KEY_ERROR)
  source_env=a.source_env_file.expanduser() if a.source_env_file else env_file
  if a.source_env_file and not source_env.is_file():p.error('--source-env-file must point to an existing file')
  source_config=dotenv_values(source_env)
  ua=(source_config.get('SEC_USER_AGENT') or config.get('SEC_USER_AGENT') or '').strip()
  fds_key=(source_config.get('FINANCIAL_DATASETS_PROFESSOR_API_KEY') or source_config.get('FINANCIAL_DATASETS_API_KEY') or '').strip()
  lseg_app_key=(source_config.get('LSEG_APP_KEY') or '').strip()
 if a.fetch_crosschecks and (a.replay or a.team_run or not a.target or a.target.lower()=='screen'):
  p.error('--fetch-crosschecks requires a fresh SEC-backed single-ticker run')
 if a.verify_only:
  from purdue_api import GEMINI_KEY_ERROR
  if not key:p.error(GEMINI_KEY_ERROR)
  from desk_flow import VerificationFlow, copy_saved_run
  from team_runtime import SingleCalls
  source=a.verify_only.expanduser().resolve()
  if (source/'team/report.md').is_file():source=source/'team'
  try:
   folder=copy_saved_run(source,a.output or PROJECT/'runs/verification',a.report,reuse_semantic=False)
   print('Verification folder: '+str(folder),flush=True)
   flow=VerificationFlow(SingleCalls(key,folder,gemini=a.provider=='gemini'))
   flow.kickoff(inputs={'folder':str(folder)})
   status=json.loads((folder/'run_status.json').read_text())
   print(f"Verifier-only status: {status['status'].upper()} "
         f"({status['unresolved_numbers']} of {status['number_count']} numbers unresolved)",flush=True)
   return 0 if status['status']=='passed' else 1
  except Exception as error:
   print('Verification failed ('+type(error).__name__+'). Check the saved run path and verification log.',
         file=sys.stderr)
   return 1
  # Credential errors occur inside the responsible part, after preserving its
  # run folder. They never trigger another provider or a missing-data fallback.
 desk=Desk(a.output or PROJECT/('runs/replay' if a.replay else 'runs/live'),key=key,ua=ua,provider=a.provider,forbidden=[value for value in (key,ua,fds_key,lseg_app_key) if value])
 try:
  if a.replay:folder=desk.replay(a.replay,revalue=a.revalue)
  else:folder=desk.execute(a.target,mode=a.mode,price=a.price,registry=a.registry,team_run=a.team_run,reuse=a.reuse_sec_inputs,start=a.start_date,discovery_start=a.discovery_start,worksheet_source=a.worksheet_source,reviewed_worksheet=a.reviewed_worksheet,archive_cache_from=a.archive_cache_from,price_cutoff=a.price_cutoff,price_calendar=a.price_calendar,live_sec=a.live_sec,peers=peers,fetch_crosschecks=a.fetch_crosschecks,financial_datasets_api_key=fds_key,lseg_app_key=lseg_app_key)
  return 0
 except PartFailure as e:
  print(e.part+' failed: '+e.error,file=sys.stderr);print('Run folder kept: '+str(e.folder.resolve()),file=sys.stderr);return 1
 except Exception as e:print('Desk failed: '+desk.redact(e),file=sys.stderr);return 1
 finally:print(f'Desk elapsed seconds: {time.perf_counter()-start:.6f}',flush=True)

if __name__=='__main__':raise SystemExit(main())
