"""Apply an explicit saved-evidence repair plan; never run analysts or fetch data."""
import argparse,hashlib,json,re
from pathlib import Path
from types import SimpleNamespace
from desk_verifier import ANNOTATION,SavedEvidence,report_numbers,source_label,marker,NUMBER
from quote_matching import direct_quote_matches
from team_runtime import ReportCompiler


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def repair(source,plan_path,output):
 source=Path(source).resolve();output=Path(output).resolve();plan=json.loads(Path(plan_path).read_text())
 if output.exists():raise FileExistsError('Revised output already exists; original/revised reports are never overwritten.')
 for name,digest in plan['input_sha256'].items():
  if sha(source/name)!=digest:raise ValueError('Saved input changed: '+name)
 draft=(source/'report.md').read_text();baseline=json.loads((source/'verifier_output.json').read_text())['marks']
 marks={m['id']:m for m in baseline};entries=report_numbers(draft);byid={e['id']:e for e in entries}
 evidence=SavedEvidence(source);facts=evidence.files.get('facts.json',{})
 compiler=ReportCompiler(SimpleNamespace(bundle=SimpleNamespace(desk=SimpleNamespace(folder=lambda:source),sources={},entities={'subject':facts})))
 compiler.next_id=max([int(e['id'][1:]) for e in entries if re.fullmatch(r'N\d+',e['id'])]+[0])
 explicit=plan['changes'];used=set();actions=[];parts=re.split(r'(\n[ \t]*\n)',draft);cursor=0;result=[]
 def record(document,line):
  if document not in evidence.texts or not 1<=line<=len(evidence.texts[document].splitlines()):raise ValueError('Planned original filing line is unavailable.')
  filing=evidence.aux.get('documents',{}).get(document)
  if not filing:raise ValueError('Planned document has no saved accession mapping.')
  return {'source_id':f'{document}:L{line}','kind':'line','document':document,'line':line,
          'quote':evidence.texts[document].splitlines()[line-1],'filing':filing}
 def compile_text(text,rec,quoted=False,ids=()):
  if quoted and not direct_quote_matches(text,rec['quote']):raise ValueError('Replacement quote is not a literal contiguous saved excerpt.')
  rendered=compiler.prose(text,[rec],source_quote=quoted)
  index=0
  def remap(match):
   nonlocal index
   data=json.loads(match[1]);desired=ids[index] if index<len(ids) else None;index+=1
   if desired:data['id']=desired
   return marker(data)
  rendered=ANNOTATION.sub(remap,rendered)
  numerical_entries=report_numbers(rendered)
  for entry in numerical_entries:
   status,reason,_=evidence.code_check(entry)
   if status!='correct':raise ValueError('Planned replacement fails code validation: '+entry['id']+': '+reason)
  if quoted:
   label=f"{rec['document']}:L{rec['line']}; filing={rec['filing']}"
   periods=sorted({e['source']['period_end'] for e in numerical_entries if e.get('source',{}).get('period_end')})
   if periods:label+='; numerical periods='+', '.join(periods)
   rendered='> '+rendered+' [source: '+label+']'
  return rendered
 for block in parts:
  start,end=cursor,cursor+len(block);cursor=end
  contained=[e for e in entries if start<=e['span'][0]<end]
  ids={e['id'] for e in contained};changes=[(i,c) for i,c in enumerate(explicit) if c['anchor'] in ids]
  if len(changes)>1:raise ValueError('Two explicit repairs address the same paragraph.')
  old_ids=[e['id'] for e in contained];replacement=block;reason=None
  if changes:
   i,change=changes[0];used.add(i);rec=record(change['document'],change['line'])
   text=change.get('text') or ANNOTATION.sub('',block).strip()
   replacement=compile_text(text,rec,change.get('quote',False),change.get('ids',[]));reason='recited_from_verified_original_line'
  elif any(marks.get(e['id'],{}).get('mark')!='correct' for e in contained):
   replacement='[Unavailable: this draft detail is withheld because its exact source, period, unit or definition remains unresolved under the retained checks.]'
   reason='withheld_unresolved_paragraph_without_inventing_a_correction'
  elif plan.get('clarify_debt_labels') and len(contained)==1 and contained[0].get('source',{}).get('kind')=='tag' and contained[0]['source'].get('tag') in {'us-gaap:LongTermDebtNoncurrent','us-gaap:LongTermDebtCurrent'}:
   from research_roles import fact_record
   entry=contained[0];row=evidence.tag_row(entry['source'])
   if row is None or evidence.code_check(entry)[0]!='correct':raise ValueError('Debt clarification is not backed by an exact saved fact.')
   fact=fact_record(row['entity'],row['concept'],row['period'],row)
   replacement=compiler.metric(fact)
   replacement=ANNOTATION.sub(lambda m:marker({**json.loads(m[1]),'id':entry['id']}),replacement)
   if block.lstrip().startswith('- '):replacement='- '+replacement
   reason='clarified_debt_definition_from_exact_selected_tag_without_changing_value_or_period'
  elif block.lstrip().startswith('> '):
   citation=re.search(r'\[source: ([^:\]]+):L(\d+)',block)
   if citation:
    rec=record(citation[1],int(citation[2]));quote=re.sub(r'\s*\[source:.*\]\s*$','',ANNOTATION.sub('',block),flags=re.S).strip()[2:]
    # Correct altered quotation characters from the saved line, never from a
    # generated paraphrase. Newly introduced numbers must pass all code checks.
    literal=quote if direct_quote_matches(quote,rec['quote']) else rec['quote']
    try:
     replacement=compile_text(literal,rec,True,old_ids if literal==quote else []);reason='literal_quote_with_its_own_definition'
    except ValueError:
     replacement='[Unavailable: this quotation is withheld because the original saved line does not establish every quoted numerical detail under the retained checks.]';reason='withheld_unresolved_original_quotation'
  if replacement!=block:
   actions.append({'old_ids':old_ids,'reason':reason,'original_start_line':draft.count('\n',0,start)+1,
                   'new_ids':[e['id'] for e in report_numbers(replacement)]})
  result.append(replacement)
 if len(used)!=len(explicit):raise ValueError('A planned repair anchor was not found in the original draft.')
 revised=''.join(result);checked=report_numbers(revised)
 if len({e['id'] for e in checked})!=len(checked):raise ValueError('Repair produced duplicate number IDs.')
 if revised.splitlines()[0]!=draft.splitlines()[0]:raise ValueError('Filings provenance line changed.')
 code_failures=[]
 for entry in checked:
  status,reason,_=evidence.code_check(entry)
  if status!='correct':code_failures.append({'id':entry['id'],'status':status,'reason':reason})
 audit={'source_run':str(source),'source_report_sha256':plan['input_sha256']['report.md'],
        'original_marks':{status:sum(m['mark']==status for m in baseline) for status in ('correct','wrong','unsupported')},
        'actions':actions,'old_nonfinancial_identifiers':[m['id'] for m in baseline if m['id'] not in byid],
        'eligible_numbers':len(checked),'code_failures':code_failures,
        'limits':'Numerical repair only. Original analyst/Manager review records are preserved, not rerun. Omitted details are not proved false; no source or period is inferred. Mandatory full semantic verification is still required.'}
 output.parent.mkdir(parents=True,exist_ok=True)
 with output.open('x') as f:f.write(revised)
 audit_path=output.with_suffix('.repair.json')
 with audit_path.open('x') as f:json.dump(audit,f,indent=2);f.write('\n')
 print('Revised report: '+str(output));print('Repair audit: '+str(audit_path));print('Eligible numbers: '+str(len(checked))+'; code failures: '+str(len(code_failures)))
 return audit


def main(argv=None):
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('source',type=Path);p.add_argument('--plan',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args(argv)
 repair(a.source,a.plan,a.output)
if __name__=='__main__':main()
