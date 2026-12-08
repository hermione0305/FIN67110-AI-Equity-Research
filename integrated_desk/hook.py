"""Local output hook. It validates artifacts without changing facts or marks."""
import json,subprocess,time
from pathlib import Path
from .storage import digest,iter_names

def check(path,root,forbidden=()):
 path=Path(path);root=Path(root).resolve()
 if path.is_symlink() or not path.resolve().is_relative_to(root):raise ValueError('Output escapes the desk run folder: '+path.name)
 path=path.resolve()
 # Stream credentials checks, including matches crossing read boundaries.
 secrets=[s.encode() for s in forbidden if s and len(s)>6];tail=b''
 with path.open('rb') as f:
  while chunk:=f.read(1024*1024):
   data=tail+chunk
   if any(s in data for s in secrets):raise ValueError('Credential detected in output: '+str(path.relative_to(root)))
   tail=data[-max([len(s) for s in secrets]+[1]):]
 if path.suffix=='.json':
  if path.stat().st_size>8*1024*1024 and path.name=='registry.json':
   for _ in iter_names(path):pass
  else:
   with path.open('rb') as f:json.load(f,parse_constant=lambda s:(_ for _ in ()).throw(ValueError('Nonfinite JSON output')))
 elif path.suffix=='.jsonl':
  with path.open() as f:
   for line in f:
    if line.strip():json.loads(line)
 if path.name=='final_report.md':
  if (root/'inputs/lab07/reviewed.md').exists():
   from .reviewed import validate_final
   validate_final(path,root)
  else:
   from .pipeline import compose
   if path.read_text()!=compose(root):raise ValueError('Final report is not the exact verified-team and worksheet pipeline join')
 return {'path':path.relative_to(root).as_posix(),'sha256':digest(path),'status':'passed'}

class Hook:
 def __init__(self,root,forbidden=(),command=None):self.root=Path(root).resolve();self.forbidden=forbidden;self.command=command;self.receipts={}
 def relocate(self,root):self.root=Path(root).resolve()
 def scan(self):
  start=time.perf_counter()
  try:return self._scan()
  finally:print(f'Hook elapsed seconds: {time.perf_counter()-start:.6f}',flush=True)
 def _scan(self):
  for path in sorted(self.root.rglob('*')):
   if not path.is_file() or '.desk_audit' in path.relative_to(self.root).parts:continue
   relative=path.relative_to(self.root).as_posix();sha=digest(path)
   if self.receipts.get(relative,{}).get('sha256')==sha:continue
   record=check(path,self.root,self.forbidden)
   if self.command:
    result=subprocess.run([*self.command,str(path.resolve())],cwd=self.root,input=json.dumps(record),text=True,capture_output=True,timeout=60)
    if result.returncode:raise ValueError('Output hook rejected '+relative+': '+result.stderr.strip()[:500])
   self.receipts[relative]=record
  worksheet_file=self.root/'worksheet/worksheet.json'
  if (self.root/'inputs/lab07/reviewed.md').exists() and (self.root/'worksheet/worksheet.md').exists():
   from .reviewed import validate
   validate(self.root)
  if worksheet_file.exists() and not (self.root/'inputs/lab07/reviewed.md').exists():
   from .worksheet import compute,render
   join=json.loads((self.root/'team/worksheet_input.json').read_text())
   if join['rules']!=json.loads((self.root/'inputs/worksheet_rules.json').read_text()) or join['spinoff']!=json.loads((self.root/'inputs/spinoff.json').read_text()):raise ValueError('Worksheet join differs from frozen pipeline inputs')
   expected=compute(self.root/'team',join['rules'],join['spinoff'])
   if json.loads(worksheet_file.read_text())!=expected or (self.root/'worksheet/worksheet.md').read_text()!=render(expected):raise ValueError('Worksheet output differs from its saved-input Python calculation')
  if (self.root/'team/run_status.json').exists():
   status=json.loads((self.root/'team/run_status.json').read_text())
   if status.get('status')=='passed':
    from desk_verifier import report_numbers,SavedEvidence
    entries=report_numbers((self.root/'team/report.md').read_text(encoding='utf-8'));evidence=SavedEvidence(self.root/'team')
    result=json.loads((self.root/'team/verifier_output.json').read_bytes())
    if not result.get('semantic_completed') or not entries or {m['id'] for m in result['marks']}!={e['id'] for e in entries} or any(m['mark']!='correct' for m in result['marks']):raise ValueError('Team verification is incomplete or has unresolved marks')
    for entry in entries:
     if evidence.code_check(entry)[0]!='correct':raise ValueError('Team source no longer passes code verification: '+entry['id'])
  if (self.root/'final_report.md').exists():
   from .pipeline import compose
   if (self.root/'final_report.md').read_text()!=compose(self.root):raise ValueError('Final report is not the exact verified-team and worksheet pipeline join')
  target=self.root/'.desk_audit';target.mkdir(exist_ok=True)
  # Receipts are hook-internal attestations, not recursively hooked content.
  from .storage import put
  put(target/'hook_receipts.json',list(self.receipts.values()))
