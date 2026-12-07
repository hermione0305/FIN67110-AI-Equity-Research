"""Local Lab 05 page connected to exactly the same desk.py command."""
import argparse,json,re,subprocess,sys,threading
from pathlib import Path
from uuid import uuid4
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlparse
from integrated_desk.pipeline import PROJECT,TICKER
from integrated_desk.storage import digest

class Jobs:
 def __init__(self,output):self.output=Path(output).resolve();self.jobs={};self.lock=threading.Lock()
 def launch(self,target,mode='auto',price=None):
  if target.lower()!='screen' and not TICKER.fullmatch(target.upper()):raise ValueError('Enter a ticker or screen')
  if mode not in ('auto','annual','quarterly'):raise ValueError('Invalid reporting mode')
  if price is not None:
   import math
   price=float(price)
   if not math.isfinite(price) or price<=0:raise ValueError('Price must be positive and finite')
  identifier=uuid4().hex;job={'id':identifier,'status':'running','lines':[],'folder':None,'error':None}
  with self.lock:self.jobs[identifier]=job
  argv=[sys.executable,'-u','-B',str(PROJECT/'desk.py'),target,'--mode',mode,'--output',str(self.output)]
  if price is not None:argv+=['--price',str(price)]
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
  return path.read_text()
 def latest(self):
  manifests=sorted(self.output.glob('*/manifest.json'),key=lambda p:p.stat().st_mtime,reverse=True)
  for path in manifests:
   data=json.loads(path.read_text());report=path.parent/'final_report.md'
   if data.get('status') in ('completed','completed_with_limitations','empty_screen') and report.is_file() and digest(report)==data.get('final_sha256'):
    identifier=uuid4().hex
    with self.lock:self.jobs[identifier]={'id':identifier,'status':'completed','lines':['Opened a completed saved desk report.'],'folder':str(path.parent),'error':None}
    return {'id':identifier}
  raise ValueError('No completed saved desk report is available')

def handler(jobs):
 class Handler(BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def send(self,status,text,kind='application/json'):
   data=text.encode();self.send_response(status);self.send_header('Content-Type',kind+'; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'");self.end_headers();self.wfile.write(data)
  def do_GET(self):
   path=urlparse(self.path).path
   try:
    if path=='/':return self.send(200,(PROJECT/'lab05/index.html').read_text(),'text/html')
    if path=='/api/latest':return self.send(200,json.dumps(jobs.latest()))
    m=re.fullmatch(r'/api/(status|report)/([0-9a-f]{32})',path)
    if not m:return self.send(404,json.dumps({'error':'Not found'}))
    if m[1]=='report':return self.send(200,jobs.report(m[2]),'text/markdown')
    return self.send(200,json.dumps(jobs.get(m[2])))
   except (KeyError,ValueError,FileNotFoundError) as exc:self.send(404,json.dumps({'error':str(exc)}))
  def do_POST(self):
   if self.path!='/api/run':return self.send(404,json.dumps({'error':'Not found'}))
   origin=self.headers.get('Origin')
   if origin and origin not in ('http://'+self.headers.get('Host',''),):return self.send(403,json.dumps({'error':'Use the local desk page'}))
   try:
    length=int(self.headers.get('Content-Length','0'))
    if not 0<length<=4096:raise ValueError('Invalid request size')
    data=json.loads(self.rfile.read(length));job=jobs.launch(str(data.get('target','')).strip(),data.get('mode','auto'),data.get('price'))
    self.send(202,json.dumps({'id':job}))
   except (ValueError,TypeError) as exc:self.send(400,json.dumps({'error':str(exc)}))
 return Handler

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8080);p.add_argument('--output',type=Path,default=PROJECT/'runs/live');a=p.parse_args()
 server=ThreadingHTTPServer(('127.0.0.1',a.port),handler(Jobs(a.output)));print(f'Lab 05 desk: http://127.0.0.1:{server.server_port}',flush=True)
 try:server.serve_forever()
 except KeyboardInterrupt:pass
 finally:server.server_close()
if __name__=='__main__':main()
