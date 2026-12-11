"""Local research desk connected to exactly the same desk.py command."""
import argparse,json,os,re,subprocess,sys,threading
from pathlib import Path
from uuid import uuid4
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse
from integrated_desk.pipeline import PROJECT,TICKER
from integrated_desk.storage import digest
from integrated_desk.valuation import annual_sales_growth
from report_chat import ChatUnavailable, answer_question, validate_conversation

class Jobs:
 def __init__(self,output,env_file=None,purdue_env_file=None,source_env_file=None,fetch_crosschecks=False):self.output=Path(output).resolve();self.env_file=env_file;self.purdue_env_file=purdue_env_file;self.source_env_file=source_env_file;self.fetch_crosschecks=fetch_crosschecks;self.jobs={};self.lock=threading.Lock()
 def launch(self,target,mode='auto',price=None,peers='',provider='gemini'):
  if target.lower()!='screen' and not TICKER.fullmatch(target.upper()):raise ValueError('Enter a ticker or screen')
  if provider not in ('gemini','purdue'):raise ValueError('Invalid model provider')
  if mode not in ('auto','annual','quarterly'):raise ValueError('Invalid reporting mode')
  if not isinstance(peers,str):raise ValueError('Enter peer symbols separated by spaces or commas')
  peers=list(dict.fromkeys(peers.upper().replace(',',' ').split()))
  if peers and (target.lower()=='screen' or any(not TICKER.fullmatch(symbol) or symbol==target.upper() for symbol in peers)):
   raise ValueError('Use valid peer symbols distinct from the subject in a single-ticker run')
  if price is not None:
   import math
   price=float(price)
   if not math.isfinite(price) or price<=0:raise ValueError('Price must be positive and finite')
  identifier=uuid4().hex;job={'id':identifier,'status':'running','lines':[],'folder':None,'error':None}
  with self.lock:self.jobs[identifier]=job
  argv=[sys.executable,'-X','utf8','-u','-B',(PROJECT/'desk.py').as_posix(),target,'--mode',mode,'--provider',provider,'--output',str(self.output)]
  if price is not None:argv+=['--price',str(price)]
  if peers:argv+=['--peers',*peers]
  if self.env_file is not None:argv+=['--env-file',str(self.env_file)]
  if provider=='purdue' and self.purdue_env_file is not None:argv+=['--purdue-env-file',str(self.purdue_env_file)]
  if self.fetch_crosschecks:
   argv+=['--fetch-crosschecks']
   source_env=self.source_env_file or self.env_file
   if source_env is not None:argv+=['--source-env-file',str(source_env)]
  def work():
   try:
    env={**os.environ,'PYTHONUTF8':'1','PYTHONIOENCODING':'utf-8'}
    process=subprocess.Popen(argv,cwd=PROJECT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,encoding='utf-8',shell=False,env=env)
    for line in process.stdout:
     line=line.rstrip()
     with self.lock:
      job['lines'].append(line);job['lines']=job['lines'][-80:]
      for prefix in ('Run folder: ','Run folder kept: '):
       if line.startswith(prefix):
        folder=Path(line[len(prefix):]).resolve()
        if folder.is_relative_to(self.output):job['folder']=str(folder)
    code=process.wait()
    with self.lock:
     job['status']='completed' if code==0 else 'failed'
     if code:job['error']=next((x for x in reversed(job['lines']) if 'failed:' in x),'Desk command failed')
   except Exception as exc:
    with self.lock:job.update(status='failed',error=str(exc))
  threading.Thread(target=work,daemon=True).start();return identifier
 def get(self,identifier):
  with self.lock:
   if identifier not in self.jobs:raise KeyError(identifier)
   return dict(self.jobs[identifier])
 def report(self,identifier):
  job=self.get(identifier)
  if job['status']!='completed' or not job['folder']:raise ValueError('Final report is not available')
  path=(Path(job['folder'])/'final_report.md').resolve()
  if not path.is_relative_to(self.output):raise ValueError('Report escapes output directory')
  status = self.summary(Path(job['folder']))
  if status is None:raise ValueError('Final report did not pass the saved report integrity check')
  try:return path.read_text(encoding='utf-8')
  except UnicodeDecodeError:return path.read_text(encoding='cp1252')
 def summary(self,folder):
  manifest=folder/'manifest.json';report=folder/'final_report.md'
  try:
   saved=json.loads(manifest.read_text())
   if saved.get('status') not in ('completed','completed_with_limitations','empty_screen') or digest(report)!=saved.get('final_sha256'):
    return None
   result={'status':saved['status'],'ticker':saved.get('ticker'),'decision_blockers':{}}
   status=folder/'status.json'
   expected=saved.get('artifacts',{}).get('status.json')
   if expected and status.is_file() and digest(status)==expected:
    data=json.loads(status.read_text())
    result['decision_blockers']=data.get('decision_blockers',{})
    result['client_view']=data.get('client_view')
   def sealed(name):
    path=folder/name
    expected=saved.get('artifacts',{}).get(name)
    if expected and path.is_file() and digest(path)==expected:
     return json.loads(path.read_text(encoding='utf-8'))
    return {}
   worksheet=sealed('worksheet/worksheet.json')
   records=sealed('team/quarterly_facts.json')
   team_status=sealed('team/run_status.json')
   growth=records.get('ratio:subject:quarter_revenue_growth_pct',{}).get('value')
   if growth is not None:
    result['revenue_growth']=dict(percent=growth, period='Quarter')
   elif observation:=annual_sales_growth(sealed('team/facts.json'), 'Fiscal year'):
    result['revenue_growth']=dict(percent=float(observation['growth'])*100, period='Fiscal year')
   count=team_status.get('number_count')
   unresolved=team_status.get('unresolved_numbers')
   if type(count) is int and type(unresolved) is int and 0<=unresolved<=count:
    result.update(number_count=count,verified_count=count-unresolved)
   result['valuations']=worksheet.get('decision_valuations',{})
   result['reference_close']=sealed('inputs/closing_price.json')
   result['price']=result['reference_close'].get('close') or worksheet.get('inputs',{}).get('user_price_USD_per_share')
   return result
  except (OSError,ValueError):
   return None
 def latest(self):
  manifests=sorted(self.output.glob('*/manifest.json'),key=lambda p:p.stat().st_mtime,reverse=True)
  for path in manifests:
   if self.summary(path.parent) is not None:
    identifier=uuid4().hex
    with self.lock:self.jobs[identifier]={'id':identifier,'status':'completed','lines':['Opened a completed saved desk report.'],'folder':str(path.parent),'error':None}
    return {'id':identifier}
  raise ValueError('No completed saved desk report is available')

PREPARED_KR_RUN = 'KR_2026-12-09_14-50-16_144544-0500_b526e5088c'

def prepared_case():
 folder=PROJECT/'checkpoint_evidence/checkpoint4'/PREPARED_KR_RUN
 summary=Jobs(folder.parent).summary(folder)
 if summary is None or summary.get('ticker')!='KR':
  raise ValueError('The prepared KR report is missing or failed its integrity check')
 manifest=json.loads((folder/'manifest.json').read_text(encoding='utf-8'))
 def verified_json(name):
  path=folder/name
  if not path.is_file() or digest(path)!=manifest['artifacts'].get(name):
   raise ValueError('The prepared KR evidence failed its integrity check')
  return json.loads(path.read_text(encoding='utf-8'))
 status=verified_json('team/run_status.json')
 records=verified_json('team/quarterly_facts.json')
 recommendation=(PROJECT/'WEEK_7/KR_CLIENT_RECOMMENDATION.md').read_text(encoding='utf-8')
 recommendation=recommendation.replace(f'(../checkpoint_evidence/checkpoint4/{PREPARED_KR_RUN}/final_report.md#', '(#')
 recommendation=recommendation.replace('(CLIENT_DECISION_LOG.md)', '(/client-decision-log)')
 return {
  **summary,
  'kind':'prepared',
  'run_id':PREPARED_KR_RUN,
  'release_quarter_end':records['quarter:subject:revenue:current']['period_end'],
  'growth':records['ratio:subject:quarter_revenue_growth_pct']['value'],
  'verified_count':status['number_count']-status['unresolved_numbers'],
  'number_count':status['number_count'],
  'report':recommendation+'\n\n'+(folder/'final_report.md').read_text(encoding='utf-8'),
 }

def handler(jobs):
 class Handler(BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def send(self,status,text,kind='application/json'):
   data=text.encode();self.send_response(status);self.send_header('Content-Type',kind+'; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'");self.end_headers();self.wfile.write(data)
  def do_GET(self):
   path=urlparse(self.path).path
   try:
    if path=='/':return self.send(200,(PROJECT/'lab05/index.html').read_text(encoding='utf-8'),'text/html')
    if path=='/api/prepared':return self.send(200,json.dumps(prepared_case()))
    if path=='/client-decision-log':
     return self.send(200,(PROJECT/'WEEK_7/CLIENT_DECISION_LOG.md').read_text(encoding='utf-8'),'text/plain')
    if path=='/api/latest':return self.send(200,json.dumps(jobs.latest()))
    m=re.fullmatch(r'/api/(status|report)/([0-9a-f]{32})',path)
    if not m:return self.send(404,json.dumps({'error':'Not found'}))
    if m[1]=='report':return self.send(200,jobs.report(m[2]),'text/markdown')
    job=jobs.get(m[2])
    if job['status']=='completed' and job['folder']:
     job['summary']=jobs.summary(Path(job['folder']))
    return self.send(200,json.dumps(job))
   except (KeyError,ValueError,FileNotFoundError) as exc:self.send(404,json.dumps({'error':str(exc)}))
  def do_POST(self):
   route=urlparse(self.path).path
   if route not in ('/api/run','/api/chat'):return self.send(404,json.dumps({'error':'Not found'}))
   origin=self.headers.get('Origin')
   if origin and origin not in ('http://'+self.headers.get('Host',''),):return self.send(403,json.dumps({'error':'Use the local desk page'}))
   try:
    length=int(self.headers.get('Content-Length','0'))
    limit=196608 if route=='/api/chat' else 4096
    if not 0<length<=limit:raise ValueError('Invalid request size')
    data=json.loads(self.rfile.read(length))
    if not isinstance(data,dict):raise ValueError('Expected a JSON object')
    if route=='/api/chat':
     question,history=validate_conversation(data)
     provider=data.get('provider','gemini')
     if provider not in ('gemini','purdue'):raise ValueError('Select Gemini or Purdue GenAI.')
     report_id=data.get('report_id')
     if report_id=='prepared':
      report=prepared_case()['report']
     elif isinstance(report_id,str) and re.fullmatch(r'[0-9a-f]{32}',report_id):
      report=jobs.report(report_id)
     else:
      raise ValueError('Open a report before asking a question.')
     configured_env=(jobs.purdue_env_file or jobs.env_file) if provider=='purdue' else jobs.env_file
     env_file=Path(configured_env).expanduser() if configured_env else PROJECT/'.env'
     return self.send(200,json.dumps(answer_question(report,question,history,env_file,provider=provider),ensure_ascii=False))
    job=jobs.launch(str(data.get('target','')).strip(),data.get('mode','auto'),data.get('price'),data.get('peers',''),data.get('provider','gemini'))
    self.send(202,json.dumps({'id':job}))
   except ChatUnavailable as exc:self.send(503,json.dumps({'error':str(exc)}))
   except (ValueError,TypeError) as exc:self.send(400,json.dumps({'error':str(exc)}))
   except Exception:
    # Keep provider diagnostics and request details off the client-facing page.
    self.send(502,json.dumps({'error':'The assistant could not complete this request. The saved report is unchanged.'}))
 return Handler

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8080);p.add_argument('--output',type=Path,default=PROJECT/'runs/live');p.add_argument('--env-file',type=Path);p.add_argument('--purdue-env-file',type=Path,help='Optional separate .env containing the Purdue API_KEY');p.add_argument('--source-env-file',type=Path,help='Local .env containing Financial Datasets, LSEG and SEC credentials');p.add_argument('--fetch-crosschecks',action='store_true',help='Fetch Financial Datasets data and the LSEG close for each Desk run');a=p.parse_args()
 server=ThreadingHTTPServer(('127.0.0.1',a.port),handler(Jobs(a.output,a.env_file,a.purdue_env_file,a.source_env_file,a.fetch_crosschecks)));print(f'Equity Research Desk: http://127.0.0.1:{server.server_port}',flush=True)
 try:server.serve_forever()
 except KeyboardInterrupt:pass
 finally:server.server_close()
if __name__=='__main__':main()
