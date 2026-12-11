"""Wait for a saved screen, retry its queue once, audit and re-score saved inputs.

This coordinator never marks missing evidence complete and never modifies an
input report. Output paths and remaining failures are recorded in outcome.json.
"""
import argparse,json,os,time
from pathlib import Path
from .seeker import main as run_seeker
from .resume import atomic_json,digest
from .audit import audit_run,compare_scores


def new_run(args,output):
 output.mkdir(parents=True,exist_ok=True);before=set(output.iterdir())
 run_seeker([*args,'--output',str(output)])
 created=[p for p in output.iterdir() if p not in before and p.is_dir()]
 if len(created)!=1:raise RuntimeError('Cannot uniquely identify the generated run')
 return created[0]


def zero_weight(source,output):
 output.mkdir(parents=True,exist_ok=True)
 factors=json.loads((source/'factors.json').read_text());factors['factors']['market_cap']['weight']=0
 config=output/'zero_market_cap_factors.json';atomic_json(config,factors)
 start=json.loads((source/'run_input.json').read_text())['start_date']
 return new_run([start,'--registry-input',str(source/'registry.json'),'--factors',str(config)],output)


def disposition(audit,comparison):
 complete=audit.get('run_status',{}).get('candidates_remaining')==0
 passed=all(v is True for k,v in audit['checks'].items() if k!='window_days')
 prices=all(p['regular_unadjusted_after_distribution'] for p in audit['prices'])
 return ('audited_with_coverage_limits' if complete and passed and prices and not audit['source_errors']
         and not audit['retryable_failures'] and comparison['passed'] else 'needs_review')


def finalize(source,output):
 source=Path(source).resolve();output=Path(output).resolve()
 if not (source/'report.md').is_file():raise ValueError('The saved run has no report; cannot finalize unfinished work')
 output.mkdir(parents=True,exist_ok=True)
 status=json.loads((source/'run_status.json').read_text())
 if status['candidates_remaining']:
  print('Retrying unfinished/transient candidates once; durable completed results remain skipped.',flush=True)
  source=new_run(['--resume-from',str(source)],output/'retry')
 audit=audit_run(source);atomic_json(source/'audit.json',audit)
 zero=zero_weight(source,output/'zero_weight')
 a=json.loads((source/'registry.json').read_text());b=json.loads((zero/'registry.json').read_text())
 comparison=compare_scores(json.loads((source/'screen.json').read_text()),json.loads((zero/'screen.json').read_text()),'market_cap')
 comparison['same_saved_inputs']=digest(a['names'])==digest(b['names']) and a['asof']==b['asof']
 comparison['passed']=comparison['passed'] and comparison['same_saved_inputs']
 atomic_json(zero/'zero_weight_comparison.json',comparison)
 outcome={'status':disposition(audit,comparison),'report':str(source/'report.md'),
  'zero_weight_report':str(zero/'report.md'),'audit':str(source/'audit.json'),
  'comparison':comparison,'counts':audit['run_status'].get('counts'),
  'candidates_remaining':audit['run_status'].get('candidates_remaining'),
  'source_errors':len(audit['source_errors']),'warning_count':audit['warning_count'],
  'limitations':audit['limits'],'coverage_gaps':audit['coverage_gaps'],
  'meaningful_nonzero_weight_comparison':comparison['retained_nonzero_points_checked']>0}
 atomic_json(output/'outcome.json',outcome);print(json.dumps(outcome,indent=2),flush=True)
 return outcome


def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('run',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--wait-pid',type=int);a=p.parse_args(argv)
 if a.wait_pid:
  while True:
   try:os.kill(a.wait_pid,0)
   except ProcessLookupError:break
   time.sleep(30)
 try:finalize(a.run,a.output)
 except Exception as exc:
  atomic_json(a.output/'finalization_error.json',{'error':str(exc),'type':type(exc).__name__})
  raise
 return 0
if __name__=='__main__':raise SystemExit(main())
