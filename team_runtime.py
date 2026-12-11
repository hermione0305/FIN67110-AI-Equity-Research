"""Fixed graph services. Models return content/checks, never graph transitions."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
import io
import contextlib
import json
from functools import partial
from pathlib import Path
import re
import sys
import time
from uuid import uuid4

from jsonschema import validate
from pydantic import BaseModel, Field
from crewai.tools import BaseTool

from equity_desk import CONCEPTS, ROOT, STEPS, save_json
from research_roles import (ADVISOR, FINANCIAL, MANAGER, RESEARCH, PARTS, OWNERS,
                            CATALOGUE, EXTRA_RATIOS, SourceBundle, StrategyManager, check_claim, peer_pe_supported)
from desk_verifier import NUMBER, PERIOD_LABELS, SavedEvidence, arithmetic, dec, marker, numeric, report_numbers, source_label
from period_binding import PeriodResolver,quote_token_span,token_amount
from quote_matching import quote_matches

from purdue_api import settings as provider_settings, client_for, check_client_origin, request_parameters, request_budget
from purdue_api import GEMINI_SETTINGS

ROLES = ROOT / 'roles'


def unique_folder(company, parent=None):
    parent = Path(parent or ROOT / 'research_data')
    parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime('%Y-%m-%d_%H-%M-%S_%f%z')
    safe = re.sub(r'[^\w.-]+', '_', company).strip('._') or 'unresolved'
    while True:
        path = parent / f'{safe}_{stamp}_{uuid4().hex[:10]}'
        try:
            path.mkdir(exist_ok=False)
            return path, stamp
        except FileExistsError:
            continue


def audit(folder, name, value):
    path = Path(folder) / 'nodes'
    path.mkdir(exist_ok=True)
    with (path / (name + '.json')).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write('\n')


def provider_error_detail(exc):
    body = getattr(exc, 'body', None)
    if isinstance(body, list) and body and isinstance(body[0], dict):
        body = body[0]
    return body.get('error', body) if isinstance(body, dict) else body


def gemini_retry_delay(exc, attempt):
    status = getattr(exc, 'status_code', None)
    if status in (500, 502, 503, 504):
        return 2 ** attempt
    detail = provider_error_detail(exc)
    if status != 429 or not isinstance(detail, dict):
        return None
    for item in detail.get('details', []):
        if item.get('@type') == 'type.googleapis.com/google.rpc.RetryInfo':
            delay = re.fullmatch(r'(\d+(?:\.\d+)?)s', item.get('retryDelay', ''))
            if delay:
                seconds = float(delay.group(1))
                if seconds <= 60:
                    return max(2 ** attempt, seconds + 1)
    return None


class SingleCalls:
    """One role response per visit, with bounded retries for temporary Gemini errors."""
    def __init__(self, key, folder, client=None, model=None, *, gemini=False):
        if client is None:
            client = client_for(key, gemini=gemini)
        check_client_origin(client, gemini=gemini)
        config = GEMINI_SETTINGS if gemini else provider_settings()
        self.client, self.folder, self.model = client, Path(folder), model or config.model
        self.provider = 'Google Gemini' if gemini else 'Purdue GenAI Studio'
        self.backend = config.backend
        self.request_parameters = partial(request_parameters, config=config) if gemini else request_parameters
        self.request_budget = partial(request_budget, config=config) if gemini else request_budget
        self._secret = key
        self.counts = {}
        self.outcomes = {}

    def redact(self, value):
        if isinstance(value,dict): return {k:self.redact(v) for k,v in value.items()}
        if isinstance(value,(list,tuple)): return [self.redact(v) for v in value]
        if isinstance(value,str):
            if self._secret: value=value.replace(self._secret,'[REDACTED]')
            return re.sub(r'\bsk-[A-Za-z0-9_-]+','[REDACTED]',value)
        return value

    def diagnostic(self, exc, stage, response=None):
        body = getattr(exc,'body',None)
        detail = provider_error_detail(exc)
        if isinstance(detail,str): detail={'message':detail}
        detail = detail if isinstance(detail,dict) else {}
        text=detail.get('message') or detail.get('detail') or (body if isinstance(body,str) else '')
        if not isinstance(text,str): text=json.dumps(text)
        code,kind = detail.get('code'),detail.get('type')
        if not code and re.search(r'context length|input length',text,re.I): code='context_length_exceeded'
        quota = (code in {'insufficient_quota','credit_balance_exhausted'}
                 or kind=='insufficient_quota' or getattr(exc,'status_code',None)==429)
        quota_help = ('Check Purdue account access or contact RCAC; no paid-provider fallback is allowed.'
                      if self.backend != 'gemini' else 'Check Google Gemini account access and quota.')
        result = {'stage':stage,'exception':type(exc).__name__,
                  'http_status':getattr(exc,'status_code',None),'api_code':code,'api_type':kind,
                  'api_message':text[:8000],
                  'request_id':getattr(exc,'request_id',None),
                  'response_id':getattr(response,'id',None),
                  'finish_reason':(response.choices[0].finish_reason if response is not None and getattr(response,'choices',None) else None),
                  'provider':self.provider, 'model':self.model,
                  'action':(quota_help
                            if quota else f'Inspect the saved {self.provider} response and diagnostic.')}
        if stage=='schema_validation':
            result['validation_path'] = list(getattr(exc,'absolute_path',[]))
            result['validation_message'] = str(getattr(exc,'message','Schema validation failed.'))[:1000]
        if stage=='response_status' and (response is None or (
                not getattr(response,'choices',None) and getattr(response,'id',None) is None)):
            result['api_code'] = 'null_response'
            result['action'] = f'{self.provider} returned JSON null, which may indicate throttling. Wait before a new run; this visit is not retried.'
        return self.redact(result)

    def call(self, role, packet, schema, calculator=None):
        count = self.counts.get(role, 0) + 1
        # Verifier batches are internal to its one mandatory graph node. Analyst
        # and Manager repair limits stay at two; each batch has one SDK request.
        if role != 'Verifier' and count > 2:
            raise RuntimeError('Role call bound exceeded: ' + role)
        self.counts[role] = count
        basename = role.lower().replace(' ', '_')
        instructions = (ROLES / (basename + '.md')).read_text(encoding='utf-8')
        name = f'{basename}_{count}'
        input_record={'instructions_file':'roles/'+basename+'.md','instructions':instructions,
                      'packet':packet,'schema':schema,'provider':self.provider,
                      'model':self.model,'backend':self.backend}
        response,stage = None,'context_budget'
        try:
            body=self.request_parameters(self.model,instructions,packet,schema,role=role)
            budget=self.request_budget(body)
            if role==RESEARCH and not budget['fits']:
                from research_context import select_research_packet
                from source_table_context import (
                    pack_dense_tables, pack_source_tables, unpack_source_tables,
                )

                audit(self.folder,name+'_full_input',input_record)
                audit(self.folder,name+'_full_budget',budget)

                def build_request(candidate):
                    return self.request_parameters(self.model,instructions,candidate,schema,role=role)

                original_packet = packet
                encoding = 'positional'
                for encoding, pack in (('named', pack_source_tables), ('positional', pack_dense_tables)):
                    packet = pack(original_packet)
                    body = build_request(packet)
                    budget = self.request_budget(body)
                    audit(self.folder, f'{name}_table_{encoding}_budget', budget)
                    if budget['fits']:
                        break

                selection_artifact = None
                preserved_packet = original_packet
                if not budget['fits']:
                    preserved_packet, selection = select_research_packet(
                        original_packet,
                        lambda candidate: self.request_budget(build_request(pack_dense_tables(candidate))),
                    )
                    packet = pack_dense_tables(preserved_packet)
                    body = build_request(packet)
                    budget = self.request_budget(body)
                    selection_artifact = name+'_excerpt_selection.json'
                    audit(self.folder,name+'_excerpt_selection',selection)

                if (json.dumps(unpack_source_tables(packet), sort_keys=True)
                        != json.dumps(preserved_packet, sort_keys=True)):
                    raise ValueError('Research source table round trip changed the request; request remains blocked.')
                input_record = {**input_record, 'packet': packet, 'source_table_encoding': encoding,
                                'full_input_artifact': name+'_full_input.json'}
                if selection_artifact:
                    input_record['selection_artifact'] = selection_artifact
            audit(self.folder,name+'_input',input_record)
            audit(self.folder,name+'_budget',budget)
            if not budget['fits']:
                raise RuntimeError('Request exceeds the deployed context budget; no claims or evidence may be silently dropped.')
            stage='api_request'
            attempts = 3 if self.backend == 'gemini' else 1
            for attempt in range(1, attempts + 1):
                try:
                    response = self.client.chat.completions.create(**body)
                    break
                except Exception as exc:
                    delay = gemini_retry_delay(exc, attempt) if attempt < attempts else None
                    if delay is None:
                        raise
                    audit(self.folder, f'{name}_retry_{attempt}', {
                        'diagnostic':self.diagnostic(exc,stage), 'delay_seconds':delay})
                    print(f'{role} received HTTP {exc.status_code}; retrying in {delay:g}s.', flush=True)
                    time.sleep(delay)
            # Save the provider's actual Chat Completions response before parsing.
            raw = (response.model_dump(mode='json') if hasattr(response,'model_dump') else
                   {'id':getattr(response,'id',None),'choices':[
                       {'finish_reason':getattr(choice,'finish_reason',None),
                        'message':{'content':getattr(choice.message,'content',None)}}
                       for choice in getattr(response,'choices',[]) ]} if response is not None else None)
            audit(self.folder,name+'_response',self.redact(raw))
            stage = 'response_status'
            if response is None or not getattr(response,'choices',None):
                raise RuntimeError(f'{self.provider} returned null or no completion choices.')
            choice = response.choices[0]
            message = choice.message
            if (choice.finish_reason != 'stop' or getattr(message,'tool_calls',None)
                    or getattr(message,'refusal',None)):
                raise RuntimeError('Incomplete, refused, or disallowed tool-call completion.')
            if not isinstance(message.content,str) or not message.content.strip():
                raise RuntimeError(f'{self.provider} returned no final answer content; reasoning is not a substitute.')
            stage = 'json_parse'
            result = json.loads(message.content)
            stage = 'schema_validation'
            validate(result, schema)
            audit(self.folder, name + '_output', {'output':result,'response_id':response.id})
            self.outcomes.setdefault(role,[]).append({'status':'parsed','response_id':response.id})
            return result
        except Exception as exc:
            if not (self.folder/'nodes'/(name+'_input.json')).exists():
                audit(self.folder,name+'_input',input_record)
            if stage=='context_budget' and 'budget' in locals() and not (self.folder/'nodes'/(name+'_budget.json')).exists():
                audit(self.folder,name+'_budget',budget)
                if role==RESEARCH:
                    audit(self.folder,name+'_excerpt_selection_failure',{'error':self.redact(str(exc)),'request_blocked':True})
            diagnostic = self.diagnostic(exc,stage,response)
            if getattr(exc,'body',None) is not None:
                audit(self.folder,name+'_http_error_response',self.redact({
                    'http_status':getattr(exc,'status_code',None),'body':getattr(exc,'body')}))
            code = diagnostic.get('api_code') or diagnostic.get('api_type')
            suffix = ').' if self.backend == 'gemini' else '); no additional model call was made.'
            message = f'{role} failed at {stage} ({type(exc).__name__}' + (f'; {code}' if code else '') + suffix
            audit(self.folder, name + '_output', {'error':message,'diagnostic':diagnostic})
            self.outcomes.setdefault(role,[]).append({'status':'failed','diagnostic':diagnostic})
            print(message+' '+diagnostic['action'],file=sys.stderr,flush=True)
            raise RuntimeError(message) from None


class EmptyInput(BaseModel):
    pass


class DataStepTool(BaseTool):
    name: str
    description: str
    args_schema: type[BaseModel] = EmptyInput
    desk: object = Field(exclude=True, repr=False)
    step: int

    def _run(self):
        capture = io.StringIO()
        error = None
        with contextlib.redirect_stdout(capture):
            try:
                getattr(self.desk, f'step{self.step}')()
            except Exception as exc:
                error = f'{type(exc).__name__}: {exc}'
        return {'step':self.step, 'name':self.description, 'error':error, 'stdout':capture.getvalue()}


def tools_for(desk):
    descriptions=list(STEPS)
    if getattr(desk.args,'mode','annual')=='quarterly':
        descriptions[1]='Select latest original 10-Q; read Accepted time'
        descriptions[3]='Selected 10-Q quarter and year-to-date facts, kept separate'
        descriptions[5]='Quarter revenue and diluted EPS from selected 10-Q'
    return [DataStepTool(name=f'step_{i}', description=description, desk=desk, step=i)
            for i, description in enumerate(descriptions, 1)]


def prepare_bundle(desk, errors):
    try:
        bundle = SourceBundle(desk)
        # Run all optional allowlisted calculations in code, not a model tool loop.
        for entity in bundle.entities:
            for period in ('current','prior'):
                for ratio in EXTRA_RATIOS:
                    bundle.calculator({'ratio':ratio,'entity':entity,'period':period})
        documents = {form: row['accessionNumber'] for form,row in desk.selections().items()}
        if '8-K' in desk.selections():documents['earnings_release_99_1'] = desk.selections()['8-K']['accessionNumber']
        documents.update({row['document']:row['filing'] for row in bundle.additional_documents})
        skill=getattr(desk.args,'skill_output',None)
        if skill:
            import hashlib,shutil
            source=Path(skill);target=desk.folder()/'seeker_output.txt'
            if source.resolve()!=target.resolve():shutil.copyfile(source,target)
            bundle.groups['skill']=[]
            bundle.skill_file={'path':target.name,'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
                               'policy':'Read these saved output lines only. Quote literally; never recompute or derive a number.'}
            for index,line in enumerate(target.read_text().splitlines(),1):
                bundle.add('skill',{'source_id':f'skill:spinoff:L{index}','kind':'line','source_class':'skill-output',
                    'document':'seeker_output','line':index,'quote':line,'filing':'skill:spinoff'})
            documents['seeker_output']='skill:spinoff'
        save_json(desk.folder() / 'verification_facts.json', {'user_price':desk.args.price,
                  'documents':documents, 'definitions':{key:row for key,row in bundle.sources.items() if row['kind']=='definition'}})
        save_json(desk.folder() / 'role_sources.json', bundle.sources)
        return bundle
    except Exception as exc:
        errors.append('Source preparation: ' + type(exc).__name__ + ': ' + str(exc))
        return SourceBundle.unavailable(desk)


class Coordinator(StrategyManager):
    """Reuse data validation; replace the former model-selected plan with fixed allocations."""
    def __init__(self, desk, bundle, calls, errors):
        self.desk, self.bundle, self.calls, self.errors = desk, bundle, calls, errors
        self.outputs = {}
        self.plan = {role:{'task':'Perform the assigned '+role+' analysis from these sources only.',
                     'context':groups,'expected_output':'Return grounded claims, source quotes, period and definition distinctions.'}
                     for role,groups in CATALOGUE.items()}
        if getattr(bundle,'skill_file',None):self.plan[RESEARCH]['context']=[*self.plan[RESEARCH]['context'],'skill']

    def visit(self, role, titles=None, feedback=None):
        previous=deepcopy(self.outputs.get(role))
        try:
            self.analyst(role, titles, feedback)
            if feedback and previous is not None and role in (RESEARCH,FINANCIAL):
                allowed={key for group in self.plan[role]['context'] for key in self.bundle.groups[group]}
                if role==FINANCIAL: allowed.update(self.bundle.groups['ratios'])
                retained=[]
                for title in titles or []:
                    old=next((part for part in previous.get('parts',[]) if part['title']==title),None)
                    new=next((part for part in self.outputs[role].get('parts',[]) if part['title']==title),None)
                    old_good=sum(not check_claim(c,self.bundle.sources,allowed,role) for c in old.get('claims',[])) if old else 0
                    new_good=sum(not check_claim(c,self.bundle.sources,allowed,role) for c in new.get('claims',[])) if new else 0
                    if old and ((not new or not new.get('claims')) or (old_good>0 and new_good==0)):
                        self.outputs[role]['parts']=[p for p in self.outputs[role]['parts'] if p['title']!=title]+[old]
                        retained.append({'part':title,'prior_supported_claims':old_good,'repair_supported_claims':new_good,
                                         'reason':'Repair would erase content or reduce independently supported claims. Existing review errors remain.'})
                if retained:
                    save_json(self.desk.folder()/(role.lower().replace(' ','_')+'_rejected_repair.json'),{'retained_parts':retained})
                    save_json(self.desk.folder()/(role.lower().replace(' ','_')+'.json'),self.outputs[role])
        except Exception as exc:
            self.errors.append(str(exc))
            # A failed repair must not erase a previous successful draft.
            if role in self.outputs:
                save_json(self.desk.folder() / (role.lower().replace(' ','_')+'_repair_failure.json'),
                          {'error':str(exc),'prior_content_retained':True})
                return self.outputs[role]
            self.outputs[role] = ({'thesis':'Evidence unavailable.','recommendation':'Unavailable',
                'deciding_metric_id':'','rationale':'No validated numerical evidence is available.'} if role==ADVISOR
                else {'parts':[], 'metric_ids':[], **({'metrics':{}} if role==FINANCIAL else {})})
        return self.outputs[role]

    def validation(self):
        findings = super().validation()
        for role, part in ((RESEARCH, PARTS[0]), (FINANCIAL, PARTS[2])):
            claims = [claim for block in self.outputs[role].get('parts', [])
                      if block['title'] == part for claim in block.get('claims', [])]
            if not any(re.match(r'^Insight:\s*\S', claim['text'].strip()) for claim in claims):
                findings[part].append('Include a cited Insight: claim that explains a business implication.')
        if not re.match(r'^Insight:\s*\S', self.outputs[ADVISOR].get('rationale', '').strip()):
            findings[PARTS[4]].append('Begin the rationale with an Insight: and include a condition for reassessment.')
        for field in ('thesis', 'rationale'):
            if re.search(r'\d', self.outputs[ADVISOR].get(field, '')):
                findings[PARTS[4]].append('Keep advisor '+field+' free of numeric literals; select one approved metric ID and let the worksheet render its value and provenance.')
        if getattr(self.desk.args,'check_draft_numbers',False):
            compiler = ReportCompiler(self)
            evidence = SavedEvidence(self.desk.folder(),bind_fiscal_changes=True)
            for role in (RESEARCH,FINANCIAL):
                for part in self.outputs[role].get('parts',[]):
                    for index,claim in enumerate(part.get('claims',[]),1):
                        issues = compiler.draft_number_issues(claim,evidence)
                        if issues:
                            findings[part['title']].append(
                                f"Claim {index}: {' / '.join(issues)} "
                                'Use an exact source and period, or omit the unsupported sentence during repair.')
        return findings

    def manage(self):
        try:
            findings = self.review()
        except Exception as exc:
            self.errors.append(str(exc))
            findings = {part:['Manager review unavailable; repair this part once from its assigned sources.'] for part in PARTS}
        changed = False
        # The repair schedule and owner map are code. No LLM returns a next-node name.
        for role in (RESEARCH, FINANCIAL, ADVISOR):
            titles = [part for part in PARTS if OWNERS[part]==role and findings[part]]
            if role == ADVISOR and changed and not titles:
                titles = [PARTS[4]]
            if titles:
                print(role + ' — one repair pass', flush=True)
                feedback = {part:findings[part] or ['Upstream analysis changed; reassess using the updated outputs.'] for part in titles}
                self.visit(role, titles, feedback)
                if role != ADVISOR: changed = True
        if changed or any(findings.values()):
            print(MANAGER + ' — final check', flush=True)
            try:
                findings = self.review(final=True)
            except Exception as exc:
                self.errors.append(str(exc))
                findings = {part:['Final manager review unavailable.'] for part in PARTS}
        # Keep code failures even if a manager says all parts pass.
        for part,messages in self.validation().items():
            findings[part] = list(dict.fromkeys(findings[part]+messages))
        save_json(self.desk.folder() / 'review_final.json', findings)
        return ReportCompiler(self).compile(findings)


class ReportCompiler:
    def __init__(self, coordinator):
        self.coordinator = coordinator
        self.bundle = coordinator.bundle
        self.quarterly=getattr(self.bundle,'entities',{}).get('subject',{}).get('mode')=='quarterly'
        self.next_id = 0
        desk=getattr(self.bundle,'desk',None)
        texts=({p.stem:p.read_text(encoding='utf-8') for p in desk.folder().glob('*.txt')}
               if desk is not None else {})
        self.periods=PeriodResolver(texts,bind_fiscal_changes=True)

    def draft_number_issues(self, claim, evidence):
        sources = self.bundle.sources
        records = [sources[citation['source_id']] for citation in claim.get('evidence',[])
                   if citation.get('source_id') in sources]
        passages = [self.prose(claim.get('text',''),records)]
        for citation in claim.get('evidence',[]):
            record = sources.get(citation.get('source_id'))
            quote = citation.get('quote','')
            if record and record['kind']=='line' and quote_matches(quote,record['quote']):
                passages.append(self.prose(quote,[record],source_quote=True))
        issues = []
        for entry in report_numbers('\n'.join([*passages,PERIOD_LABELS])):
            status,reason,_ = evidence.code_check(entry)
            if status!='correct':
                issues.append(f"{entry['display']}: {reason}")
        return list(dict.fromkeys(issues))

    def source(self, record, definition=''):
        kind = record.get('kind')
        if kind == 'fact':
            return {'kind':'tag','entity':record['source_id'].split(':')[1], 'tag':record['tag'],
                    'period_start':record.get('period_start'),'period_end':record['period_end'],
                    'filing':record['filing'],'unit':record['unit']}
        if kind in {'line','quarter_fact'}:
            return {'kind':'line','document':record['document'],'line':record['line'],'quote':record['quote'],
                    'filing':record['filing'],'period_end':record.get('period_end') if kind=='quarter_fact' else None,
                    'filing_period_end':record.get('filing_period_end',record.get('period_end')), 'definition':definition,
                    **{key:deepcopy(record[key]) for key in ('period_start','duration','start_basis','unit','column','period_evidence','basis') if key in record}}
        if kind == 'price': return {'kind':'input'}
        return {'kind':'none'}

    def atom(self, value, source, claim, display=None, definition=''):
        self.next_id += 1
        display = display or numeric(value)
        entry = {'id':f'N{self.next_id:05d}', 'kind':'number','value':numeric(value),
                 'display':display,'source':source,'claim':claim,'definition':definition}
        return display + marker(entry)

    def prose(self, text, records, claim=None,source_quote=False):
        # Only the compiler may create executable report annotation/thesis markers.
        text = text.replace('<!--','&lt;!--').replace('-->','--&gt;')
        statement=text if source_quote else claim or text
        # Add only the original governing quarter heading for fiscal-year
        # labels in this claim. Do not borrow a year from an unrelated section.
        records=list(records)
        additions={}
        for record in records:
            if record.get('kind')!='line':continue
            for token in NUMBER.finditer(record['quote']):
                binding=self.periods.bind(record['document'],record['line'],dec(token.group()))
                if binding.get('method')!='quarter highlights heading' or binding['status']!='resolved':continue
                for line in binding.get('evidence',[]):
                    heading=self.periods.line(record['document'],line)
                    if heading.startswith('Highlights from the '):
                        additions[(record['document'],line)]={**record,'source_id':f"{record['document']}:L{line}",'line':line,'quote':heading}
                break
        records.extend(r for key,r in additions.items() if not any((old.get('document'),old.get('line'))==key for old in records))
        def replace(match):
            value = dec(match.group())
            candidates=[]
            for record in records:
                if record['kind']=='line' and value in [token_amount(m,record['quote']) for m in NUMBER.finditer(record['quote'])]:
                    original=self.periods.line(record['document'],record['line'])
                    span=quote_token_span(original,text,*match.span()) if source_quote else None
                    binding=self.periods.bind(record['document'],record['line'],value,span=span)
                    candidates.append((record,binding))
            resolved=[c for c in candidates if c[1]['status']=='resolved']
            candidates=resolved or candidates
            unique={(r['document'],r['line']) for r,b in candidates}
            if len(unique)==1:
                record,binding=candidates[0];source=self.source(record,statement)
                source['period_binding']={k:v for k,v in binding.items() if k!='evidence'}
                source['period_binding']['origin']='quote' if source_quote else 'prose'
                if not source_quote:source['claim_span']=list(match.span())
                source['period_start']=binding.get('period_start');source['period_end']=binding.get('period_end')
                if binding.get('period_start'):
                    source['start_basis']='Derived inclusively from the stated week duration and end date.'
                for key in ('duration','column','number_span','unit','column_label','comparison_period_end'):
                    if key in binding:source[key]=binding[key]
                source['period_evidence']=[{'kind':'line','document':record['document'],'line':i,
                    'quote':self.periods.line(record['document'],i),'filing':record['filing']} for i in binding.get('evidence',[])]
                return self.atom(value, source, statement, match.group(), statement)
            for record in records:
                if record['kind'] in {'fact','price'} and record.get('value') is not None and value==dec(record['value']):
                    return self.atom(value, self.source(record), statement, match.group(), statement)
            return self.atom(value, {'kind':'none'}, statement, match.group(), statement)
        return NUMBER.sub(replace, text)

    def ratio(self, record):
        name = record['source_id'].split(':')[2]
        if record.get('value') is None:
            return record.get('quote',name+': unavailable; required saved inputs or a valid period definition are missing.')
        rows = list(record.get('inputs',[]))
        definitions = {
            'quarter_revenue_growth_pct':('(a / b - 1) * 100','GAAP total revenue growth versus the comparable prior-year quarter, not annual or sequential-quarter growth; current divided by prior quarter revenue minus one, in percent. Inputs retain their stated durations, dates and displayed monetary scale.'),
            'revenue_growth_pct':('(a / b - 1) * 100','Annual revenue growth: current divided by prior revenue, minus one, in percent.'),
            'operating_margin_pct':('a / b * 100','GAAP operating income divided by total revenue for the same annual period, in percent.'),
            'return_on_average_equity_pct':('a / ((b + c) / 2) * 100','Annual net income divided by average beginning/end stockholders equity, in percent.'),
            'debt_to_equity':('(a + b) / c','Noncurrent long-term debt plus its current maturities, divided by year-end stockholders equity.'),
            'free_cash_flow_USD':('a - b','Operating cash flow minus cash payments for property, plant and equipment; not an adjusted filing definition.'),
            'price_to_earnings':('b / a','User price divided by fiscal-year GAAP diluted EPS including discontinued operations; not adjusted or trailing-twelve-month EPS.'),
            'net_margin_pct':('a / b * 100','Annual GAAP net income divided by revenue, in percent.'),
            'cash_conversion_pct':('a / b * 100','Annual operating cash flow divided by GAAP net income, in percent.'),
            'capex_to_revenue_pct':('a / b * 100','Annual cash payments for property, plant and equipment divided by revenue, in percent.'),
        }
        expression, definition = definitions[name]
        if self.quarterly:
            definition=definition.replace('Annual revenue growth','Comparable prior-year quarter revenue growth').replace('Annual GAAP','Quarterly GAAP').replace('Annual operating','Quarterly operating').replace('Annual cash','Quarterly cash').replace('same annual period','same exact quarter').replace('year-end','period-end')
            definition+=' Quarterly mode; no annualization; inputs must retain their own exact periods and selected 10-Q accession.'
        if name=='debt_to_equity' and rows and rows[0].get('tag')=='us-gaap:LongTermDebt':
            rows = [rows[0], rows[2]]
            expression,definition = 'a / b','Total long-term debt already including current maturities, divided by year-end equity; no double counting.'
        if any(r.get('value') is None for r in rows):
            return name + ': unavailable; a required saved input is missing.'
        inputs = [{'name':chr(97+i),'value':numeric(row['value']),'source':self.source(row)} for i,row in enumerate(rows)]
        selected_meanings = []
        for row in rows:
            if row.get('kind') == 'fact':
                entity = row['source_id'].split(':')[1]
                key = f"definition:{entity}:{row['tag'].split(':')[-1]}"
                meaning = self.bundle.sources.get(key,{}).get('quote')
                if meaning: selected_meanings.append(row['tag']+': '+meaning)
        if selected_meanings:
            definition += ' Selected input definitions: ' + ' | '.join(selected_meanings)
        try:
            value, display = arithmetic(expression, inputs)
        except Exception:
            return name + ': unavailable; arithmetic is undefined for the saved inputs.'
        self.next_id += 1
        entry = {'id':f'N{self.next_id:05d}','kind':'ratio','value':value,'display':display,'expression':expression,
                 'inputs':inputs,'decimal_places':6,'definition':definition,'claim':name}
        # The exact selected tags and periods make alternative accounting definitions explicit.
        details = ' | '.join(source_label(row['source']) for row in inputs)
        return name + ': ' + display + marker(entry) + (' percent' if name=='quarter_revenue_growth_pct' else '') + '\nDefinition: ' + definition + ' [source: ' + details.replace(']','') + ']'

    def metric(self, record):
        if record['kind']=='ratio': return self.ratio(record)
        if record['kind']=='quarter_fact' or (record['kind']=='fact' and record['source_id'].startswith('quarter:')):
            label=('Latest-quarter GAAP diluted EPS' if ':diluted_eps:' in record['source_id'] else
                   'Comparable prior-year quarter total revenue' if record['source_id'].endswith(':prior') else
                   'Latest-quarter total revenue')
            source=self.source(record,record.get('basis',''))
            return label+': '+self.atom(record['value'],source,label,definition=record.get('basis',''))+' '+record['unit']+' [source: '+source_label(source)+']'
        source_id = record['source_id']
        missing = record.get('value') is None
        if missing and source_id in self.bundle.required_quarter_metrics:
            return record['quote']
        name, period = source_id.split(':')[-2:]
        label = {'us-gaap:LongTermDebtNoncurrent': 'Noncurrent long-term debt (excluding current maturities)',
                 'us-gaap:LongTermDebtCurrent': 'Current portion of long-term debt',
                 'us-gaap:LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths':
                     'Current portion of long-term debt'}.get(record.get('tag'), name)
        if self.quarterly and source_id.startswith('fact:'):
            window = {'current': 'current quarter', 'prior': 'prior-year quarter',
                      'ytd_current': 'current year-to-date', 'ytd_prior': 'prior year-to-date'}.get(period, period)
            concept = CONCEPTS.get(name)
            if concept and not concept[1]:
                date = record.get('period_end')
                window = f'as of {date}' if date else f'{window} end'
            label += f' ({window})'
        if missing:
            return label + ': unavailable.'
        source = self.source(record)
        return label + ': ' + self.atom(record['value'], source, label,definition=record.get('quote','')) + ' [source: ' + source_label(source) + ']'

    def compile(self, findings):
        c = self.coordinator
        try:
            selected = c.desk.selections()
            filings = {f"{form} {row['accessionNumber']}" for form,row in selected.items()}
            if '8-K' in selected:filings.add('Exhibit 99.1 '+selected['8-K']['accessionNumber'])
        except Exception:
            filings = {'unavailable — see node errors'}
        for row in self.bundle.sources.values():
            if row['kind']=='fact': filings.add(row['filing'])
        for row in self.bundle.additional_documents:
            filings.add(row['document']+' '+row['filing'])
        lines = ['Filings read: '+'; '.join(sorted(filings)), 'Run time: '+c.desk.stamp, '', '# Equity Research Report', '',
                 'Status: '+('DRAFT — unresolved checks remain.' if any(findings.values()) or c.errors else 'Manager checks passed; independent verification follows.'),'']
        analyst_claims = sum(len(part.get('claims',[])) for role in (RESEARCH,FINANCIAL)
                             for part in c.outputs[role].get('parts',[]))
        if not analyst_claims:
            lines[5] = 'Status: FAILED — no analyst content was generated.'
            lines += ['**This is a failure record, not a completed equity-research report.**',
                      'Inspect the node error diagnostics in this run folder. No recommendation is available.','']
        for title in PARTS:
            lines += ['## '+title,'']
            if findings[title]:
                # Do not let ungrounded numerical repair messages become report evidence.
                lines += ['Review note: This part has unresolved review issues; see the saved review file.','']
            role = OWNERS[title]
            output = c.outputs[role]
            if role==ADVISOR:
                rating, thesis = output.get('recommendation'), output.get('thesis')
                if rating not in ('Buy', 'Hold', 'Sell') or not isinstance(thesis, str) or not thesis.strip():
                    lines += ['Advisor thesis or rating unavailable. See the saved advisor output and run status.','']
                    continue
                if any(findings.values()) or c.errors or not analyst_claims:
                    lines += ['Provisional advisor assessment. Review findings remain.','']
                lines += ['**'+rating+'**','', '<!-- advisor-thesis:start -->',
                          thesis.replace('<!--','&lt;!--').replace('-->','--&gt;'),
                          '<!-- advisor-thesis:end -->','']
                metric = c.outputs[FINANCIAL].get('metrics',{}).get(output.get('deciding_metric_id'))
                if metric and metric.get('value') is not None:
                    lines += ['Deciding number: '+self.metric(metric),'']
                else: lines += ['Deciding number: unavailable.','']
                lines += [self.prose(output.get('rationale',''),[]),'']
                continue
            quarter_ids=set(self.bundle.required_quarter_metrics) if role==FINANCIAL else set()
            if role==FINANCIAL:
                lines += ['### '+('Selected 10-Q quarter results (year-to-date amounts are separate)' if getattr(c.desk.args,'mode','annual')=='quarterly' else 'Latest-quarter results (separate from annual statements)'),'']
                for key in self.bundle.required_quarter_metrics:
                    record=output.get('metrics',{}).get(key)
                    lines += ['- '+self.metric(record) if record else '- Required quarterly metric omitted by the Financial Analyst; review required.','']
            allowed = {key for group in c.plan[role]['context'] for key in self.bundle.groups[group]}
            if role == FINANCIAL:
                allowed.update(self.bundle.groups['ratios'])
            for part in output.get('parts',[]):
                if part.get('title')!=title: continue
                for claim in part.get('claims',[]):
                    if role==FINANCIAL and not peer_pe_supported(claim,self.bundle.sources):
                        lines += ['Unsupported peer P/E comparison withheld: saved peer P/E evidence is unavailable.','']
                        continue
                    if check_claim(claim, self.bundle.sources, allowed, role):
                        lines += ['[Claim withheld because it did not pass source or format checks. See the saved role and review files.]','']
                        continue
                    records = [self.bundle.sources[e['source_id']] for e in claim.get('evidence',[]) if e.get('source_id') in self.bundle.sources]
                    lines += [self.prose(claim.get('text',''),records),'']
                    for citation in claim.get('evidence',[]):
                        record = self.bundle.sources.get(citation.get('source_id'))
                        if not record: continue
                        if record['source_id'] in quarter_ids: continue # Already rendered canonically above.
                        quote = citation.get('quote','')
                        if record['kind'] in {'fact','price','ratio','missing'}:
                            lines += ['Evidence: '+self.metric(record),'']
                            continue
                        # A model quote must occur in its claimed line. Otherwise the Verifier sees it as uncited.
                        trusted = [record] if quote_matches(quote,record.get('quote','')) else []
                        lines += ['> '+self.prose(quote,trusted,claim.get('text',''),source_quote=True)+' [source: '+source_label(self.source(record))+']','']
            if role==FINANCIAL:
                lines += ['### Statement facts and calculator arithmetic','']
                for record in {**output.get('statement_metrics', {}), **output.get('metrics', {})}.values():
                    if record['source_id'] in quarter_ids: continue
                    lines += ['- '+self.metric(record),'']
        lines.append(PERIOD_LABELS)
        path = c.desk.folder()/'report.md'
        with path.open('x',encoding='utf-8') as stream: stream.write('\n'.join(lines)+'\n')
        ledger = []
        for role in (RESEARCH, FINANCIAL):
            for part in c.outputs[role].get('parts', []):
                for ordinal, claim in enumerate(part.get('claims', []), 1):
                    evidence_rows = []
                    for citation in claim.get('evidence', []):
                        record = self.bundle.sources.get(citation.get('source_id'), {})
                        evidence_rows.append({
                            'source_id': citation.get('source_id'),
                            'quote': citation.get('quote'),
                            'kind': record.get('kind'),
                            'filing': record.get('filing'),
                            'line': record.get('line'),
                            'tag': record.get('tag'),
                            'period_start': record.get('period_start'),
                            'period_end': record.get('period_end'),
                            'duration': record.get('duration'),
                            'unit': record.get('unit'),
                        })
                    ledger.append({'claim_id': f'{role.lower().replace(" ", "_")}:{part.get("title")}:{ordinal}',
                                   'role': role, 'part': part.get('title'), 'text': claim.get('text'),
                                   'evidence': evidence_rows,
                                   'calculation_ids': claim.get('calculation_ids', [])})
        save_json(c.desk.folder()/'claim_ledger.json', {
            'purpose': 'Audit index for atomic narrative claims; the independent verifier must check report.md against the saved filings and must not treat this ledger as authority.',
            'claims': ledger})
        print(f'Report: {path}',flush=True)
        return str(path)
