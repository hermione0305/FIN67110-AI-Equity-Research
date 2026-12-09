"""Local research desk connected to exactly the same desk.py command."""
import argparse,json,re,subprocess,sys,threading
from pathlib import Path
from uuid import uuid4
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse
from integrated_desk.pipeline import PROJECT,TICKER
from integrated_desk.storage import digest

class Jobs:
 def __init__(self,output,env_file=None):self.output=Path(output).resolve();self.env_file=env_file;self.jobs={};self.lock=threading.Lock()
 def launch(self,target,mode='auto',price=None,peers=''):
  if target.lower()!='screen' and not TICKER.fullmatch(target.upper()):raise ValueError('Enter a ticker or screen')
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
  argv=[sys.executable,'-X','utf8','-u','-B',(PROJECT/'desk.py').as_posix(),target,'--mode',mode,'--output',str(self.output)]
  if price is not None:argv+=['--price',str(price)]
  if peers:argv+=['--peers',*peers]
  if self.env_file is not None:argv+=['--env-file',str(self.env_file)]
  def work():
   try:
    process=subprocess.Popen(argv,cwd=PROJECT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,shell=False)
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

def prepared_case():
 from equity_desk import extract_facts
 from integrated_desk.valuation import (annual_sales_growth, earlier_annual_sales_growth,
                                        growth_forecast, guidance_pro_forma, kroger_guidance, kroger_release_ytd)
 folder=PROJECT/'checkpoint_evidence/checkpoint4/kroger'
 status=json.loads((folder/'evidence/run_status.json').read_text())
 records=json.loads((folder/'evidence/quarterly_facts.json').read_text())
 worksheet=json.loads((folder/'worksheet/worksheet.json').read_text())
 rules=json.loads((PROJECT/'worksheet_rules.json').read_text(encoding='utf-8'))['decision_valuation']
 release=(folder/'team/earnings_release_99_1.txt').read_text(encoding='utf-8')
 filing=json.loads((folder/'team/selected_filings.json').read_bytes())['8-K']
 guidance=kroger_guidance(release,filing)
 ytd=kroger_release_ytd(release,filing,records)
 pro_forma={'reason':'The saved release did not establish a full-year adjusted EPS guidance range.'}
 if guidance and not ytd:
  pro_forma={'reason':'The saved release did not establish comparable year-to-date sales.'}
 if guidance and ytd:
  low,high,guide_source=guidance
  raw=json.loads((folder/'team/companyfacts_raw.json').read_text(encoding='utf-8'))
  annual=extract_facts(raw,str(raw['cik']).zfill(10))
  history=[annual_sales_growth(annual,'Latest fiscal year'),*earlier_annual_sales_growth(annual,raw),ytd]
  benchmark=json.loads((folder/'evidence/industry_growth.json').read_text(encoding='utf-8'))
  forecast=growth_forecast([row for row in history if row],benchmark,observed_downside=rules.get('observed_downside',False))
  pro_forma=guidance_pro_forma(low,high,rules,guide_source,forecast)
 valuations={'pro_forma':pro_forma,
             'market_comparables':{'reason':'The prepared case has no saved peer prices. Run annual research with at least two comparable tickers.'}}
 statement_facts=json.loads((folder/'team/facts.json').read_text())
 return {
  'ticker':'KR','kind':'prepared',
  'release_quarter_end':records['quarter:subject:revenue:current']['period_end'],
  'statement_period_end':statement_facts['selected_filing']['reportDate'],
  'price':worksheet['inputs']['user_price_USD_per_share'],
  'valuations':valuations,
  'growth':records['ratio:subject:quarter_revenue_growth_pct']['value'],
  'verified_count':status['number_count']-status['unresolved_numbers'],
  'number_count':status['number_count'],
  'report':(folder/'final_report.md').read_text(encoding='utf-8'),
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
   if self.path!='/api/run':return self.send(404,json.dumps({'error':'Not found'}))
   origin=self.headers.get('Origin')
   if origin and origin not in ('http://'+self.headers.get('Host',''),):return self.send(403,json.dumps({'error':'Use the local desk page'}))
   try:
    length=int(self.headers.get('Content-Length','0'))
    if not 0<length<=4096:raise ValueError('Invalid request size')
    data=json.loads(self.rfile.read(length));job=jobs.launch(str(data.get('target','')).strip(),data.get('mode','auto'),data.get('price'),data.get('peers',''))
    self.send(202,json.dumps({'id':job}))
   except (ValueError,TypeError) as exc:self.send(400,json.dumps({'error':str(exc)}))
 return Handler

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8080);p.add_argument('--output',type=Path,default=PROJECT/'runs/live');p.add_argument('--env-file',type=Path);a=p.parse_args()
 server=ThreadingHTTPServer(('127.0.0.1',a.port),handler(Jobs(a.output,a.env_file)));print(f'Equity Research Desk: http://127.0.0.1:{server.server_port}',flush=True)
 try:server.serve_forever()
 except KeyboardInterrupt:pass
 finally:server.server_close()
if __name__=='__main__':main()
