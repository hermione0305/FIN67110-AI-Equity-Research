"""Carry a reviewed saved worksheet without a model call or a new data fetch."""
import json,re,shutil
from pathlib import Path
from .storage import put,digest

def ingest(root,source,reviewed,ticker):
 source=Path(source).expanduser().resolve();target=root/'inputs/lab07';target.mkdir()
 inputs=json.loads((source/'worksheet_inputs.json').read_text())
 if inputs['ticker'].upper()!=ticker:raise ValueError('Reviewed worksheet ticker differs from the desk ticker')
 names=set(inputs.get('evidence_files',[]))|set(inputs['filings'])|{'facts.json','worksheet_inputs.json','worksheet_method.json','worksheet_reader.json','hook-validation.txt'}
 for name in names:
  if Path(name).name!=name:raise ValueError('Worksheet evidence must use local basenames')
  shutil.copyfile(source/name,target/name)
 shutil.copyfile(reviewed,target/'reviewed.md')
 put(target/'provenance.json',{'reviewed_source':str(Path(reviewed).resolve()),'evidence_source':str(source),'sha256':{p.name:digest(p) for p in target.iterdir() if p.is_file()}})
 check(target)

def check(folder):
 from .lab07_hook import verify
 from desk_verifier import SavedEvidence
 inputs=json.loads((folder/'worksheet_inputs.json').read_text())
 errors=list(verify((folder/'reviewed.md').read_text(),SavedEvidence(folder),json.loads((folder/'worksheet_method.json').read_text()),json.loads((folder/'worksheet_reader.json').read_text()),inputs['filings']))
 if errors:raise ValueError('Lab 07 worksheet hook: '+'; '.join(errors))
 proof=json.loads((folder/'provenance.json').read_text())
 for name,sha in proof['sha256'].items():
  if digest(folder/name)!=sha:raise ValueError('Reviewed worksheet evidence changed: '+name)
 return inputs

def run(root):
 folder=root/'inputs/lab07';inputs=check(folder)
 out=root/'worksheet';out.mkdir(exist_ok=True)
 shutil.copyfile(folder/'reviewed.md',out/'worksheet.md')
 put(out/'worksheet.json',{'kind':'reviewed_lab07','reviewed_sha256':digest(folder/'reviewed.md'),'evidence':'inputs/lab07','recomputed':False})
 put(out/'lab07_hook.json',{'status':'passed','errors':[],'scope':'Saved visible numeric claims and arithmetic; reviewed prose carried unchanged'})
 ledger=json.loads((root/'filings_read.json').read_text()) if (root/'filings_read.json').exists() else {}
 for label,url in inputs['filing_urls'].items():
  match=re.search(r'/data/(\d+)/(\d{18})/',url)
  if not match:raise ValueError('Worksheet filing URL has no accession')
  cik,digits=match.groups();acc=digits[:10]+'-'+digits[10:12]+'-'+digits[12:]
  form='Form 10' if 'statement' in label.lower() or 'form 10' in label.lower() else 'Form 4' if 'Form 4' in label else '8-K' if '8-K' in label or 'Earnings release' in label else '10-K' if '10-K' in label else '10-Q'
  row=ledger.setdefault(acc,{'accession':acc,'form':form,'cik':cik,'parts':[],'documents':[]})
  if 'reviewed Lab 07 worksheet' not in row['parts']:row['parts'].append('reviewed Lab 07 worksheet')
  if url not in row['documents']:row['documents'].append(url)
 put(root/'filings_read.json',ledger)
 return json.loads((out/'worksheet.json').read_text())

def validate(root):
 check(root/'inputs/lab07')
 if (root/'worksheet/worksheet.md').read_bytes()!=(root/'inputs/lab07/reviewed.md').read_bytes():raise ValueError('Worksheet differs from the reviewed Lab 07 original')

def validate_final(path,root):
 """Check the visible worksheet at its actual final-report line numbers."""
 from .lab07_hook import verify
 from desk_verifier import SavedEvidence
 folder=root/'inputs/lab07';inputs=check(folder)
 reviewed=(folder/'reviewed.md').read_text()
 from .pipeline import compose
 expected=compose(root)
 if not expected.endswith(reviewed):raise ValueError('Final report has no reviewed worksheet join')
 prefix=expected[:-len(reviewed)];actual=path.read_text()
 if not actual.startswith(prefix):raise ValueError('Final report verified-team prefix differs from the saved join')
 # Blank lines retain the absolute report offsets without asking the worksheet
 # hook to interpret the team's separate claim/citation schema.
 visible='\n'*prefix.count('\n')+actual[len(prefix):]
 errors=list(verify(visible,SavedEvidence(folder),json.loads((folder/'worksheet_method.json').read_text()),json.loads((folder/'worksheet_reader.json').read_text()),inputs['filings']))
 if errors:raise ValueError(path.name+': '+'; '.join(errors))
 if actual!=expected:raise ValueError('Final report is not the exact verified-team and reviewed worksheet pipeline join')
