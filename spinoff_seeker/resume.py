"""Durable per-candidate results. A continuation never modifies its source run."""
from copy import deepcopy
import hashlib,json,os
import time
import re
from pathlib import Path
from uuid import uuid4

POLICY='registration-reference-v6-fulltext'


def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def signature(rows):return digest(sorted(rows,key=lambda r:(r.get('date',''),r.get('accession',r.get('path','')))))
def atomic_json(path,value):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_name(path.name+'.'+uuid4().hex+'.tmp')
 with tmp.open('x') as f:json.dump(value,f,ensure_ascii=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
 os.replace(tmp,path)


def json_lines(path):
 if not Path(path).exists():return []
 lines=Path(path).read_text().splitlines();result=[]
 for i,line in enumerate(lines):
  if not line.strip():continue
  try:result.append(json.loads(line))
  except json.JSONDecodeError:
   if i!=len(lines)-1:raise ValueError('Corrupt interior journal line: '+str(path))
 return result


def manifest_records(path):
 path=Path(path)
 if not path.exists():return []
 for _ in range(3):
  text=path.read_text()
  try:return json.loads(text)
  except json.JSONDecodeError:time.sleep(0.03)
 # An old producer can be interrupted while rewriting the array. Recover only
 # complete metadata records; unmanifested cache files are NOT trusted.
 decoder=json.JSONDecoder();pos=text.find('[')+1;records=[]
 while pos>0 and pos<len(text):
  while pos<len(text) and text[pos] in ' \r\n\t,':pos+=1
  try:item,end=decoder.raw_decode(text,pos)
  except json.JSONDecodeError:break
  if not isinstance(item,dict):break
  records.append(item);pos=end
 return records


def cache_sources(paths):
 result=[]
 def visit(path):
  path=Path(path).resolve()
  if path in result:return
  result.append(path)
  f=path/'run_input.json'
  if f.exists():
   data=json.loads(f.read_text())
   ancestors=data.get('resume_from',[]) or []
   if isinstance(ancestors,str):ancestors=[ancestors]
   cached=data.get('cache_from')
   if cached:ancestors+=cached if isinstance(cached,list) else [cached]
   for ancestor in ancestors:visit(ancestor)
 for path in paths:visit(path)
 return result


class RunState:
 def __init__(self,folder,candidates,asof,*,sources=()):
  self.folder=Path(folder);self.folder.mkdir(parents=True,exist_ok=True)
  self.candidates=candidates;self.asof=asof;self.rows={};self.records={};self.warnings=[];self.invalid=[];self.index_day='missing'
  for source in [*sources,self.folder]:self._load(Path(source))
 def _accept(self,record,source):
  cik=record.get('cik');payload={k:v for k,v in record.items() if k!='sha256'}
  if (cik not in self.candidates or record.get('sha256')!=digest(payload)
      or record.get('asof')!=self.asof or record.get('signature')!=signature(self.candidates[cik])):
   self.invalid.append(str(source));return
  compatible=record.get('policy')==POLICY
  if record.get('status') not in {'complete','complete_with_gaps'} or not compatible:return
  if any(re.search(r'\[[^\]]*[•●][^\]]*\]|\b(?:TBD|to be determined)\b',str((f or {}).get('value','')),re.I) for f in record['row'].get('facts',{}).values()):return
  self.records[cik]=record;self.rows[cik]=record['row']
 def _load(self,source):
  if not source.exists():return
  if (source/'resume_metadata.json').exists():
   self.warnings.extend(json.loads((source/'resume_metadata.json').read_text()).get('warnings',[]))
  for f in sorted((source/'results').glob('*.json')):
   try:self._accept(json.loads(f.read_text()),f)
   except (ValueError,KeyError):self.invalid.append(str(f))
  if (source/'results').exists():return
  # Older journals lack a checksum/status. Require both durable row and a
  # complete candidate event with no unfinished filing attempts or error flag.
  f=source/'run_input.json'
  if not f.exists() or json.loads(f.read_text()).get('asof')!=self.asof:return
  events=json_lines(source/'progress.jsonl');current=None;open_work={};completed=set()
  for event in events:
   if event.get('event')=='candidates_started':
    current=event.get('cik');open_work[current]=set()
   if current is None:continue
   token=(event.get('cik'),event.get('accession'))
   if event.get('event')=='filings_started':open_work[current].add(token)
   if event.get('event')=='filings_completed':open_work[current].discard(token)
   if event.get('event')=='candidates_completed' and not open_work[current]:completed.add(current)
  definitions=source/'candidates.json'
  old=json.loads(definitions.read_text()).get('registrations',{}) if definitions.exists() else None
  for row in json_lines(source/'registry.partial.jsonl'):
   cik=row.get('cik')
   if cik in self.records or cik not in self.candidates:continue
   if old is not None:
    if cik not in old or signature(old[cik])!=signature(self.candidates[cik]):continue
   if (cik in completed and row.get('inspection_complete') is True and not row.get('inspection_error')
       and 'information_statement' not in row):
    record=self._record(row,[],False);record['legacy_source']=str(source);record['sha256']=digest({k:v for k,v in record.items() if k!='sha256'})
    self._accept(record,source)
  checkpoint=source/'checkpoint.json'
  if checkpoint.exists():
   try:
    count=json.loads(checkpoint.read_text()).get('warning_count',0)
    if count:self.warnings.append(f'Legacy source {source} checkpoint recorded {count} warnings; original warning text was not persisted. Per-result errors are retained and incomplete work is retried.')
   except ValueError:self.warnings.append('Source checkpoint was being updated; only validated result files/journal rows were accepted: '+str(source))
 def _record(self,row,warnings,retryable):
  cik=row['cik'];record={'cik':cik,'asof':self.asof,'signature':signature(self.candidates[cik]),'policy':POLICY,
   'status':'retryable_failed' if retryable else ('complete_with_gaps' if warnings else 'complete'),
   'row':deepcopy(row),'warnings':list(warnings)}
  record['sha256']=digest(record);return record
 def commit(self,row,warnings,retryable=False):
  record=self._record(row,warnings,retryable);atomic_json(self.folder/'results'/f"{row['cik']}.json",record)
  self.records[row['cik']]=record;self.rows[row['cik']]=deepcopy(row)
  self.checkpoint();return record
 def complete(self,cik):return self.records.get(cik,{}).get('status') in {'complete','complete_with_gaps'}
 def checkpoint(self):
  complete=sum(self.complete(c) for c in self.candidates)
  atomic_json(self.folder/'resume_checkpoint.json',{'asof':self.asof,'candidates_total':len(self.candidates),
   'candidates_completed':complete,'candidates_remaining':len(self.candidates)-complete,
   'results_directory':'results','invalid_source_records':self.invalid})
 def persist_imports(self):
  atomic_json(self.folder/'resume_metadata.json',{'warnings':list(dict.fromkeys(self.warnings)),'policy':POLICY,'asof':self.asof})
  for cik,record in self.records.items():atomic_json(self.folder/'results'/f'{cik}.json',record)
  self.checkpoint()
