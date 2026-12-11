"""Complete a saved equity-team worksheet with a single judgment model call."""
from __future__ import annotations
import argparse
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
import json,re,shutil,sys
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from dotenv import dotenv_values
from desk_verifier import SavedEvidence,arithmetic,numeric
from worksheet_sources import (read,put,sha,copy_seed,supplement_facts,market_snapshot,
                               collect_insiders,audit_supplement,audit_market,audit_insiders)

ROOT=Path(__file__).resolve().parent
JUDGMENT_SCHEMA={'type':'object','properties':{
    'judgment':{'type':'string'},'what_changes_view':{'type':'string'},
    'release_view':{'type':'string','enum':['more','less']},
    'material_uncertainty':{'type':'boolean'},
    'uncertainties':{'type':'array','items':{'type':'string'}},
    'source_ids':{'type':'array','items':{'type':'string'}}},
    'required':['judgment','what_changes_view','release_view','material_uncertainty','uncertainties','source_ids'],
    'additionalProperties':False}
PERSONA=('You are a conservative cash-value investor completing a retrospective academic worksheet. '
 'Use only the supplied saved filing facts, Python value cases and reference close. '
 'The supplied capitalization rates, discount and client purchase size are method inputs, not filing facts. '
 'The earnings-based owner-cash-flow proxy is historical and is not a full discounted-cash-flow valuation. '
 'A gap between the price and this proxy is not proof of mispricing or a forecast of the next session. '
 'Consider earnings quality, growth versus maintenance capital spending, reinvestment, competitive conditions '
 'and any preferred stock or dilution described in the source records. State why this is or is not a cheapness story '
 'under this method and what a future filing would need to show to change the view. '
 'Use no outside company knowledge. Never calculate, round, invent a cutoff or introduce a price target. '
 'Return the requested JSON only. Use NO numerical digits in judgment, what_changes_view or uncertainties; '
 'Python prints every amount separately. Cite at least one supplied source_id. '
 'Return a more/less direction relative to the reference price as a hypothetical retrospective exercise; '
 'do not pretend it was issued before the earnings release. The code, not you, assigns conviction and checks liquidity.')


def method_file(rules):
    constants={'low_rate':numeric(Decimal(rules['low_rate'])*100)+'%',
        'mid_rate':numeric(Decimal(rules['mid_rate'])*100)+'%',
        'minimum_discount':numeric(Decimal(rules['minimum_discount'])*100)+'%',
        'purchase_size':rules['purchase_size_USD'],'liquidity_sessions':rules['liquidity_sessions'],
        'maximum_participation':numeric(Decimal(rules['maximum_participation'])*100)+'%',
        'insider_lookback_days':90,'unidentified_preferred_deduction':0,'filing_unit_scale':1000}
    formulas={
        'owner_cash_flow':'after_tax_earnings + depreciation - capital_spending',
        'current_total_debt':'noncurrent_debt + current_debt',
        'cash_and_short_investments':'(release_cash_thousands + release_short_investments_thousands) * filing_unit_scale',
        'preferred_claim':'preferred_shares * preferred_liquidation_per_share',
        'low_equity_capitalization':'owner_cash_flow / low_rate * 100',
        'mid_equity_capitalization':'owner_cash_flow / mid_rate * 100',
        'low_common_equity':'low_equity_capitalization - preferred_claim',
        'mid_common_equity':'mid_equity_capitalization - preferred_claim',
        'low_common_value_per_share':'low_common_equity / common_shares',
        'mid_common_value_per_share':'mid_common_equity / common_shares',
        'price_to_low_case':'close / low_common_value_per_share',
        'low_case_discount_pct':'(low_common_value_per_share - close) / low_common_value_per_share * 100',
        'maximum_purchase_price':'low_common_value_per_share * (100 - minimum_discount) / 100',
        'historical_annual_pe':'close / annual_gaap_diluted_eps',
        'purchase_share_pct':'purchase_size / median_daily_dollar_volume * 100',
    }
    return {'worksheet_version':'completed-cash-value-v1','constants':constants,'formulas':formulas,
        'supplied_rules':rules,
        'completion_assumptions':[
          'Historical after-tax net income plus depreciation minus all cash capital spending is treated as a post-interest equity cash-flow proxy. Working-capital changes, net borrowing, future growth and maintenance/growth capex separation are not modeled.',
          'Do not add reported cash or deduct debt again: net income already reflects financing and investment income. Cash and debt balances are shown as risk context.',
          'Where separately disclosed preferred stock is outstanding, deduct its liquidation preference from equity capitalization before dividing by actual common shares. No as-converted common shares or capped-call benefit is added. This is a conservative preferred-claim approximation, not a forecast of conversion value.',
          'Where the selected balance sheet does not separately identify a preferred claim, use a zero preferred deduction as a disclosed method assumption; do not label it an SEC fact.',
          'Use actual total common shares across all common classes at the saved quarter end, not basic/diluted weighted-average annual shares or a single class count. Changes after that balance-sheet date are not estimated.',
          'Review issuer-linked, non-derivative Form 4 code P acquisitions filed and accepted during the prior ninety-calendar-day window. A code P purchase can be open market or private. Missing or unreconciled amended evidence prevents a completed count.',
          'The supplied minimum discount governs a price-versus-low-case entry screen. Conviction is high only if the discount passes, liquidity passes and the judgment identifies no material uncertainty; otherwise it is low.',
          'The worksheet is a retrospective designated-company exercise, not a representation that another group actually selected the names or that the view preceded the release.'],
        'judgment_persona_origin':'Completion persona drafted for this exercise from the supplied rules; not represented as the group original handwritten persona.'}


class Writer:
    def __init__(self,folder,method):self.folder=Path(folder);self.method=method;self.values={};self.records={};self.lines=[]
    def text(self,text=''):self.lines.append(text)
    def number(self,label,value,rule,display=None):
        value=Decimal(str(value));self.values[label]=value
        self.records[label]={'value':numeric(value),'source':rule,'arithmetic':display}
        amount=numeric(value)
        if rule.startswith('method|'):
            key=rule.split('|')[1];original=self.method['constants'][key]
            amount=str(original)
        line='- '+label+': '+amount+' [source: '+rule+']'
        if display is not None:line+=' [arithmetic: '+display+']'
        self.lines.append(line)
        return value
    def fact(self,label,row):
        return self.number(label,row['val'],'tag|'+row['tag']+'|'+str(row.get('start') or '-')+'|'+row['end']+'|'+row['accn']+'|'+row['unit'])
    def constant(self,label,key=None):
        key=key or label;raw=self.method['constants'][key]
        return self.number(label,str(raw).replace('%',''),'method|'+key)
    def calculate(self,label):
        expression=self.method['formulas'][label]
        value,display=arithmetic(expression,[{'name':k,'value':str(v)} for k,v in self.values.items()])
        return self.number(label,value,'calc|'+label,display)


def qualitative_sources(folder):
    result={};patterns=[('capital_and_reinvestment',r'(?i)efficient use of capital|capital expenditures|capital spending'),
        ('earnings_quality',r'(?i)amortization.*intangible|non.?operating.*income|net income'),
        ('competition',r'(?i)highly competitive|intense competition|competitive market')]
    for name,pattern in patterns:
        for doc in ['10-Q','10-K']:
            path=Path(folder)/(doc+'.txt')
            if not path.exists():continue
            found=next(((i,line) for i,line in enumerate(path.read_text(encoding='utf-8').splitlines(),1) if re.search(pattern,line)),None)
            if found:
                i,line=found;result[name]={'document':doc,'line':i,'quote':line};break
    return result


def apply_review(folder,judgment):
    result=deepcopy(judgment);path=Path(folder)/'worksheet_review.json'
    if not path.exists():return result
    review=read(path)
    for source in review['sources']:
        lines=(Path(folder)/(source['document']+'.txt')).read_text(encoding='utf-8').splitlines()
        if lines[source['line']-1]!=source['quote']:raise ValueError('Reviewed judgment source does not match saved filing line')
    for correction in review['corrections']:
        field=correction['field']
        if field not in ('judgment','what_changes_view') or result[field]!=correction['before']:
            raise ValueError('Judgment review does not identify the original prose exactly')
        if re.search(r'\d',correction['after']):raise ValueError('Reviewed prose introduced numerical literals')
        result[field]=correction['after']
    return result


def make_judgment(folder,packet,key):
    from purdue_api import settings,client_for,request_parameters,request_budget
    from jsonschema import validate
    folder=Path(folder)
    schema=deepcopy(JUDGMENT_SCHEMA)
    schema['properties']['judgment']['minLength']=150
    schema['properties']['what_changes_view']['minLength']=100
    schema['properties']['source_ids'].update(minItems=1,uniqueItems=True)
    schema['properties']['source_ids']['items']['enum']=list(packet['context']['qualitative_filing_sources'])
    maximum=Decimal(packet['context']['python_value_cases']['maximum_purchase_price']['value'])
    direction='more' if Decimal(packet['context']['reference_close']['value'])<=maximum else 'less'
    schema['properties']['release_view']['enum']=[direction]
    instructions=PERSONA+' Use source_ids only from the qualitative_filing_sources object keys. The retrospective exercise direction follows the Python entry screen, as constrained by the output schema. what_changes_view must describe concrete conditions in a FUTURE FILING, not a direction label. Do not suggest that mandatory preferred conversion is optional.'
    put(folder/'worksheet_judgment_input.json',{'instructions':instructions,'packet':packet,'schema':schema})
    (folder/'worksheet_persona.md').write_text(instructions+'\n',encoding='utf-8')
    client=client_for(key);config=settings();body=request_parameters(config.model,instructions,packet,schema);body['max_tokens']=8192
    body['reasoning_effort']='low'
    budget=request_budget(body);put(folder/'worksheet_judgment_budget.json',budget)
    if not budget['fits']:raise ValueError('Worksheet judgment input exceeds deployed model context')
    try:
        response=client.chat.completions.create(**body)
        raw=response.model_dump(mode='json')
        encoded=json.dumps(raw,ensure_ascii=False).replace(key,'[REDACTED]')
        (folder/'worksheet_judgment_response.json').write_text(encoded+'\n',encoding='utf-8')
        if response.choices[0].finish_reason!='stop':raise ValueError('Judgment model response is incomplete')
        output=json.loads(response.choices[0].message.content);validate(output,schema)
        prose=[output['judgment'],output['what_changes_view'],*output['uncertainties']]
        if any(re.search(r'\d',s) for s in prose):raise ValueError('Model judgment introduced a numerical literal')
        if not output['source_ids'] or not set(output['source_ids'])<=set(packet['context']['qualitative_filing_sources']):raise ValueError('Judgment did not cite available filing sources')
        put(folder/'worksheet_judgment_output.json',output)
        return output
    finally:client.close()


def complete(source,folder,market_cache,rules_path,resume=False):
    source=Path(source).resolve();folder=Path(folder).resolve()
    if not resume:
        if folder.exists():raise FileExistsError('Preserve previous worksheet runs; choose a new output folder')
        copy_seed(source,folder);supplement_facts(folder)
    else:
        if read(folder/'source_provenance.json')['source_run']!=str(source):raise ValueError('Resume source differs')
        if not (folder/'team_facts_original.json').exists():shutil.copyfile(source/'facts.json',folder/'team_facts_original.json')
    rules=read(rules_path);method=method_file(rules)
    shutil.copyfile(rules_path,folder/'worksheet_rules.json');put(folder/'worksheet_method.json',method)
    facts=read(folder/'facts.json');selected=read(folder/'selected_filings.json');company=read(folder/'company.json');ticker=company['ticker']
    # EDGAR index displays Eastern time. Localize it, including daylight saving.
    cutoff=datetime.fromisoformat(selected['8-K']['accepted']).replace(tzinfo=ZoneInfo('America/New_York')).isoformat()
    reader=market_snapshot(market_cache,folder,ticker,cutoff,int(rules['liquidity_sessions']))
    config=dotenv_values(ROOT/'.env');key=config.get('PURDUE_GENAI_API_KEY') or config.get('API_KEY');ua=config.get('SEC_USER_AGENT')
    if not (folder/'insider_scan.json').exists():collect_insiders(folder,cutoff,ua)
    insiders=audit_insiders(folder);audit_supplement(folder);audit_market(folder,reader,int(rules['liquidity_sessions']))
    filings={name+'.txt':row['accessionNumber'] for name,row in selected.items()}
    filings['earnings_release_99_1.txt']=selected['8-K']['accessionNumber']
    urls={form+' '+row['accessionNumber']:row['primary_url'] for form,row in selected.items()}
    urls['Earnings release '+selected['8-K']['accessionNumber']]=selected['8-K']['release_url']
    for r in read(folder/'insider_scan.json')['filings']:urls['Form 4 '+r['accession']]=r['url']
    w=Writer(folder,method)
    w.text('Filings read: '+' | '.join('['+name+']('+url+')' for name,url in urls.items()))
    w.text('# '+company['title']+' ('+ticker+'): completed worksheet');w.text()
    w.text('Retrospective designated-company exercise. Selection treatment is an exercise assumption supplied by the user. This file does not attest who actually selected the company.')
    w.text('Worksheet completed: '+datetime.now().astimezone().date().isoformat()+'. Price cutoff: '+cutoff+'. The saved quarterly report may have been filed after the earnings cutoff; this is an after-the-event study, not a pre-release forecast.')
    w.text('Annual fiscal period: '+facts['current_period']['start']+' through '+facts['current_period']['end']+'; annual filing date: '+selected['10-K']['filingDate']+'. Quarter-end shares and debt: '+selected['10-Q']['reportDate']+'; quarterly filing date: '+selected['10-Q']['filingDate']+'. Release filing date: '+selected['8-K']['filingDate']+'.')
    w.text('Financial statement amounts are USD; counts are shares; rates and discounts are percentages; multiples are times. Python prints all arithmetic to six decimal places. Historical annual cash flow is not annualized from a quarter.');w.text()
    w.text('## Spinoff facts');w.text('Parent, distribution ratio and dates, separation debt, cash to a former parent, retained parent liabilities and restrictions: not applicable. No applicable seeker entry was supplied. No spinoff facts or forced-selling explanation are invented.');w.text()
    w.text('## Annual filing facts and owner cash flow')
    for label,concept in [('after_tax_earnings','net_income'),('depreciation','worksheet_depreciation'),('capital_spending','capex'),('annual_gaap_diluted_eps','diluted_eps')]:w.fact(label,facts['concepts'][concept]['current'])
    w.calculate('owner_cash_flow');w.text()
    w.text('Sources: [Annual report]('+selected['10-K']['primary_url']+'), consolidated income statement, property and equipment/depreciation note and cash-flow statement. The tag citations state each exact fiscal period and accession.');w.text()
    w.text('## Common shares and capital structure')
    for label,concept in [('common_shares','worksheet_common_shares'),('noncurrent_debt','worksheet_noncurrent_debt'),('current_debt','worksheet_current_debt')]:w.fact(label,facts['concepts'][concept]['current'])
    w.calculate('current_total_debt')
    from worksheet_sources import release_cash
    cash=release_cash(folder);put(folder/'release_cash_receipt.json',cash)
    w.text('Release balance-sheet cash and short-term investments are USD thousands as of '+cash['end']+'. They are risk context, not added to the equity capitalization. The older quarter-end shares and debt above retain their own dates. Unit caption: earnings release, L'+str(cash['caption_line'])+'.')
    for label,row in [('release_cash_thousands',cash['cash']),('release_short_investments_thousands',cash['short_investments'])]:
        w.number(label,row['value'],'line|earnings_release_99_1.txt|'+cash['accession']+'|'+str(row['line'])+'|Consolidated Balance Sheets; USD thousands as of '+cash['end'])
    w.constant('filing_unit_scale');w.calculate('cash_and_short_investments')
    if 'worksheet_preferred_shares' in facts['concepts']:
        for label,concept in [('preferred_shares','worksheet_preferred_shares'),('preferred_liquidation_per_share','worksheet_preferred_liquidation_per_share'),('preferred_carrying_value','worksheet_preferred_carrying_value')]:w.fact(label,facts['concepts'][concept]['current'])
        w.calculate('preferred_claim')
        w.text('The preferred claim deduction uses disclosed shares times liquidation preference. It is a conservative proxy for the claim ahead of common equity. Mandatory conversion and capped calls can change its economic effect; no additional as-converted shares are counted here.')
    else:
        w.constant('preferred_claim','unidentified_preferred_deduction')
        w.text('The zero preferred deduction above is the stated method assumption when no positive preferred claim is selected. The dated balance-sheet evidence is retained; this does not establish future issuance.')
    w.text('Sources: [Quarterly report]('+selected['10-Q']['primary_url']+'), consolidated balance sheet and stockholders equity/earnings-per-share notes. Total common shares include all common classes. The count is the dated balance-sheet count; later issuance and repurchases are not estimated.');w.text()
    w.text('## Method and value cases')
    w.text('The supplied rates capitalize a historical post-interest cash-flow proxy directly as equity before any preferred claim. Reported cash is not added and debt is not deducted a second time. This is not a full free-cash-flow-to-equity or discounted-cash-flow model: working capital, net borrowing, future growth, earnings normalization, and the maintenance/growth split of capital spending are not modeled.')
    for label in ['low_rate','mid_rate','minimum_discount']:w.constant(label)
    for label in ['low_equity_capitalization','mid_equity_capitalization','low_common_equity','mid_common_equity','low_common_value_per_share','mid_common_value_per_share']:w.calculate(label)
    if w.values['low_common_value_per_share']<=0:raise ValueError('No positive common low case; comparison cannot be completed by inventing a value')
    w.text();w.text('## Dated price and comparison with the low case')
    w.text('Source: LSEG historical pricing, unadjusted regular-session Close, dated '+reader['trading_date']+' for '+reader['ric']+'. This is the last scheduled regular close strictly before the saved earnings filing time. The saved reader retains the raw field names and request receipt.')
    w.text('Retrieval timestamp basis: '+reader['retrieved_at_basis']+' This is not represented as an exact provider retrieval time.')
    w.number('close',reader['close'],'price')
    for label in ['price_to_low_case','low_case_discount_pct','maximum_purchase_price','historical_annual_pe']:w.calculate(label)
    w.text('A negative discount means that the reference price is above the low value case. The historical annual P/E uses the fiscal-year GAAP diluted EPS printed above; it is not a trailing-twelve-month multiple or annualized quarterly EPS.');w.text()
    w.text('## Insider purchases')
    w.constant('insider_lookback_days');scan=read(folder/'insider_scan.json')
    w.text('Window: '+scan['start']+' through '+scan['end']+', with filings accepted by '+scan['cutoff']+'. Scope: issuer-linked Form 4 filings in the saved complete history; non-derivative code P acquisitions only. Code P can indicate an open-market or private purchase. Awards, option exercises and sales do not count.')
    for label in ['filings_count','purchases_count','purchased_shares']:w.number(label,insiders[label],'insider|'+label)
    w.text('The count describes this bounded review. It does not establish that no insider purchase occurred outside the reviewed window or filing coverage. Full filing accessions, original XML and transaction records are retained in the insider scan evidence.');w.text()
    w.text('## Judgment')
    qualitative=qualitative_sources(folder)
    packet={'task':'Write the worksheet judgment and a retrospective more/less view from the supplied facts and Python cases. No calculations.',
        'context':{'company':company,'annual_period':facts['current_period'],
            'filing_inputs':{k:w.records[k] for k in ['after_tax_earnings','depreciation','capital_spending','common_shares','current_total_debt','preferred_claim']},
            'python_value_cases':{k:w.records[k] for k in ['owner_cash_flow','low_common_value_per_share','mid_common_value_per_share','low_case_discount_pct','maximum_purchase_price']},
            'reference_close':{'value':reader['close'],'currency':'USD','date':reader['trading_date']},
            'qualitative_filing_sources':qualitative,'method_assumptions':method['completion_assumptions']},
        'expected_output':{'schema':'judgment, what_changes_view, release_view, material_uncertainty, uncertainties, source_ids','no_model_arithmetic':True}}
    if (folder/'worksheet_judgment_output.json').exists():
        old=read(folder/'worksheet_judgment_input.json')
        if old['packet']!=packet:raise ValueError('Changed judgment packet requires a new worksheet run, not silent reuse')
        judgment=read(folder/'worksheet_judgment_output.json')
    else:judgment=make_judgment(folder,packet,key)
    judgment=apply_review(folder,judgment)
    w.text(judgment['judgment']);w.text();w.text('What would change the view: '+judgment['what_changes_view'])
    for source_id in judgment['source_ids']:
        source_record=qualitative[source_id];doc=source_record['document']
        w.text('Judgment source: ['+source_id+']('+selected[doc]['primary_url']+'), '+doc+', L'+str(source_record['line'])+'.')
    w.text();w.text('## Can you buy the stated size?')
    # Liquidity enters only after the one judgment call. No bars or volumes are
    # supplied in the judgment packet.
    for label in ['purchase_size','liquidity_sessions','maximum_participation']:w.constant(label)
    median_value=median([Decimal(b['close'])*Decimal(b['volume']) for b in reader['bars']])
    w.number('median_daily_dollar_volume',median_value,'volume');w.calculate('purchase_share_pct')
    liquidity=w.values['purchase_share_pct']<=w.values['maximum_participation']
    w.text('Liquidity result: '+('passes' if liquidity else 'fails')+' the supplied maximum-participation rule for the stated purchase size. Daily dollar volume is close times reported daily shares; it is a proxy for capacity, not a guarantee of execution or bid-ask spread.');w.text()
    discount=w.values['low_case_discount_pct']>=w.values['minimum_discount']
    conviction='high' if discount and liquidity and not judgment['material_uncertainty'] else 'low'
    w.text('## Not known')
    unknowns=list(dict.fromkeys(judgment['uncertainties']+[
        'The maintenance versus growth portion of capital spending.',
        'Sustainable owner cash flow after normalizing investment gains, working-capital requirements and future financing.',
        'Whether the simplified capitalization rates and historical earnings adequately reflect future growth and business risk.',
        'The exact current diluted share count after post-balance-sheet issuance, repurchases, awards and any preferred conversion.',
        'Whether any forced selling explains the price; no spinoff seller evidence is supplied.']))
    for item in unknowns:w.text('- '+item)
    w.text();w.text('## Worksheet view')
    w.text('View: '+judgment['release_view']+' than the reference price.')
    w.text('The exercise direction follows the low-case entry screen. It is a directional hypothesis, not a return prediction established by the valuation calculation.')
    w.text('Conviction: '+conviction+'.')
    w.text('Deciding number: low_case_discount_pct, printed above with its Python arithmetic and exact filing and price inputs.')
    w.text('Entry screen: '+('passes' if discount else 'fails')+' the supplied minimum discount to the low case. Conviction is high only when the discount and liquidity rules both pass and the judgment identifies no material uncertainty; otherwise it is low.')
    w.text('Record status: practice / after. The worksheet was written after the earnings filing and is excluded from a pre-release hit-rate score. This worksheet view is separate from the saved team Advisor rating; the team report is carried unchanged.')
    text='\n\n'.join(line for line in w.lines if line)+'\n';(folder/'worksheet.md').write_text(text,encoding='utf-8')
    result={'ticker':ticker,'status':'pending_hook','completed_at':datetime.now().astimezone().isoformat(),
        'records':w.records,'judgment':judgment,'liquidity_passed':liquidity,'entry_screen_passed':discount,
        'conviction':conviction,'view':judgment['release_view'],'source_run':str(source),'price_date':reader['trading_date'],
        'price_cutoff':reader['cutoff'],'retrospective':True,'spinoff':'not applicable','selection_treatment':'designated exercise companies'}
    put(folder/'worksheet_result.json',result)
    evidence_names=['release_cash_receipt.json','companyfacts_raw.json','worksheet_fact_receipts.json','source_provenance.json','team_facts_original.json',
        'company.json','filings.json','selected_filings.json','lseg_daily_raw.csv','lseg_request.json','insider_scan.json',
        'worksheet_rules.json','worksheet_result.json','worksheet_judgment_input.json','worksheet_judgment_output.json',
        'worksheet_judgment_response.json','worksheet_judgment_budget.json','worksheet_persona.md']
    evidence_names += [r['file'] for r in scan['filings']]
    evidence_names += [name for name in ('worksheet_review.json','judgment_retry_provenance.json') if (folder/name).exists()]
    # Original source receipts also seal the saved original HTML and text files.
    evidence_names += [n for n in read(folder/'source_provenance.json')['files'] if n not in ('facts.json','worksheet_reader.json','worksheet_inputs.json','worksheet_method.json')]
    put(folder/'worksheet_inputs.json',{'ticker':ticker,'filings':filings,'filing_urls':urls,
        'evidence_files':sorted(set(evidence_names)),'cutoff':reader['cutoff'],'selection_treatment':'designated exercise companies'})
    from integrated_desk.lab07_hook import verify
    errors=list(verify(text,SavedEvidence(folder),method,reader,filings))
    if errors:
        put(folder/'worksheet_check.json',{'status':'failed','errors':errors})
        raise ValueError('Worksheet hook refused completion: '+'; '.join(errors))
    result['status']='completed';put(folder/'worksheet_result.json',result)
    put(folder/'worksheet_check.json',{'status':'passed','errors':[],'visible_numeric_claims':len(w.records),
        'scope':'Original SEC inputs, exact XBRL rows, LSEG bar/date/volume checks, complete bounded Form 4 scan, printed arithmetic, method constants and view policy.'})
    (folder/'hook-validation.txt').write_text('passed: worksheet visible numbers and evidence checks\n',encoding='utf-8')
    names=set(read(folder/'worksheet_inputs.json')['evidence_files'])|set(filings)|{'facts.json','worksheet_inputs.json','worksheet_method.json','worksheet_reader.json','worksheet.md','worksheet_check.json','hook-validation.txt'}
    put(folder/'worksheet_manifest.json',{'files':{name:sha(folder/name) for name in sorted(names)},'status':'completed'})
    print('Completed worksheet:',folder/'worksheet.md',flush=True)
    print('View:',result['view'],'; conviction:',conviction,'; price date:',reader['trading_date'],flush=True)
    return folder


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('saved_team',type=Path);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--market-cache',type=Path,required=True,help='Folder containing an original unadjusted LSEG CSV and request receipt')
    p.add_argument('--rules',type=Path,default=ROOT/'worksheet_rules.json');p.add_argument('--resume',action='store_true')
    a=p.parse_args();complete(a.saved_team,a.output,a.market_cache,a.rules,a.resume)


if __name__=='__main__':main()
