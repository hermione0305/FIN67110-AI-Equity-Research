"""Pipeline consumer: read saved team files only. No network, model, or SEC client."""
import json
from decimal import Decimal
from pathlib import Path
from .storage import put

def compute(team,rules,spinoff):
 team=Path(team);facts=json.loads((team/'facts.json').read_text());mode=facts.get('mode','annual')
 result={'mode':mode,'period':facts['current_period'],'spinoff':'not applicable' if spinoff is None else spinoff,
         'rules':rules,'inputs':{},'calculations':{},'unavailable':{},'sources':{}}
 def take(name,concept):
  row=facts.get('concepts',{}).get(concept,{}).get('current')
  if row and row.get('unit')=='USD':
   result['inputs'][name]=str(row['val']);result['sources'][name]={'file':'team/facts.json','tag':row['tag'],'accession':row['accn'],'start':row.get('start'),'end':row['end'],'unit':row['unit']}
   return row
  result['unavailable'][name]='No exact saved USD fact for the selected reporting period.'
 net=take('after_tax_earnings','net_income');capex=take('capital_spending','capex')
 if mode=='annual' and net and capex:
  raw=json.loads((team/'companyfacts_raw.json').read_text()) if (team/'companyfacts_raw.json').exists() else {}
  dep=None
  for tag in ('Depreciation',):
   rows=[r for r in raw.get('facts',{}).get('us-gaap',{}).get(tag,{}).get('units',{}).get('USD',[])
         if r.get('accn')==net['accn'] and r.get('start')==net.get('start') and r.get('end')==net['end'] and r.get('form') in ('10-K','10-K/A')]
   if len({r['val'] for r in rows})==1:
    dep=rows[0];result['inputs']['depreciation']=str(dep['val']);result['sources']['depreciation']={'file':'team/companyfacts_raw.json','tag':'us-gaap:'+tag,'accession':dep['accn'],'start':dep['start'],'end':dep['end'],'unit':'USD'};break
  if dep is None:result['unavailable']['depreciation']='No allowlisted depreciation fact with the same accession and exact annual period.'
  if dep and Decimal(str(capex['val']))>=0:
   a,b,c=[Decimal(str(r['val'])) for r in (net,dep,capex)];owner=a+b-c
   result['calculations']['owner_cash_flow']={'value':str(owner),'unit':'USD','arithmetic':f'{a} + {b} - {c} = {owner}','inputs':['after_tax_earnings','depreciation','capital_spending']}
   if owner>0:
    for key in ('low','mid'):
     rate=Decimal(rules[key+'_rate'])
     if not 0<rate<1:raise ValueError('Worksheet capitalization rates must be between zero and one')
     result['calculations'][key+'_cash_flow_capitalization']={'value':str(owner/rate),'unit':'USD','arithmetic':f'{owner} / {rate} = {owner/rate}','inputs':['owner_cash_flow',key+'_rate']}
   else:result['unavailable']['value_cases']='Owner cash flow is not positive; no positive value case is established.'
 else:result['unavailable']['owner_cash_flow']='Annual owner cash flow and value cases are unavailable in quarterly mode or when the matched annual operands are missing. No annualization.'
 # Existing team output does not supply the full ownership, purchase, liquidity,
 # and separation worksheet. Missing inputs stay missing; this consumer never
 # fetches additional filings or treats a configured method input as a fact.
 for name in ('insider_purchases','median_daily_dollar_volume','per_share_value','release_view'):
  result['unavailable'][name]='Required reviewed inputs are not present in the saved team output.'
 aux=json.loads((team/'verification_facts.json').read_text()) if (team/'verification_facts.json').exists() else {}
 price=aux.get('user_price')
 if price is not None:
  value=Decimal(str(price))
  if value.is_finite() and value>0:
   result['inputs']['user_price_USD_per_share']=str(value);result['sources']['user_price_USD_per_share']={'kind':'user_input','file':'team/verification_facts.json','unit':'USD/share'}
 else:result['unavailable']['market_close']='No saved closing price and trading date. A user-supplied price is not relabeled as a market close.'
 result['limitations']='Saved-input worksheet only. Missing separation, ownership and liquidity evidence is not estimated. Cash-flow capitalization is not equity value or a recommendation.'
 if 'decision_valuation' in rules:
  from . import valuation
  def saved(path):
   return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}
  growth_evidence={}
  if rules['decision_valuation'].get('growth_method')=='annual_ytd_industry':
   raw=saved(team/'companyfacts_raw.json')
   growth_evidence['earlier']=valuation.earlier_annual_sales_growth(facts,raw)
   filings=saved(team/'selected_filings.json')
   selection=filings.get('10-Q')
   html=team/'10-Q.html'
   if raw and selection and html.is_file():
    from quarterly_mode import extract_quarterly_facts
    quarterly=extract_quarterly_facts(raw,facts['cik'],selection,html.read_bytes())
    growth_evidence['ytd']=valuation.ytd_sales_growth(quarterly)
   release=team/'earnings_release_99_1.txt'
   if (rules['decision_valuation'].get('use_kr_adjusted_guidance')
       and int(facts.get('cik') or 0)==56873 and release.is_file()):
    text=release.read_text(encoding='utf-8')
    growth_evidence['guidance']=valuation.kroger_guidance(
     text,filings.get('8-K',{}))
    if growth_evidence['guidance']:
     release_ytd=valuation.kroger_release_ytd(text,filings['8-K'],saved(team/'quarterly_facts.json'))
     if release_ytd and release_ytd['current_period']>(growth_evidence.get('ytd') or {}).get('current_period',''):
      growth_evidence['ytd']=release_ytd
  result['decision_valuations']=valuation.compute(
   facts,rules['decision_valuation'],saved(team/'peers.json'),saved(team.parent/'inputs/peer_closes.json'),**growth_evidence)
  if any('base' in method for method in result['decision_valuations'].values()):
   del result['unavailable']['per_share_value']
 return result

def decision_blockers(data):
    """Explain which saved worksheet inputs can support a price comparison."""
    unavailable = data.get('unavailable', {})
    blockers = {
        name: unavailable[name]
        for name in ('after_tax_earnings', 'capital_spending', 'depreciation',
                     'owner_cash_flow', 'value_cases', 'per_share_value', 'release_view')
        if name in unavailable
    }
    if data.get('kind') == 'reviewed_lab07':
        return {'reviewed_worksheet': 'Confirm the reviewed valuation and dated reference price with the client.'}

    calculations = data.get('calculations', {})
    if 'owner_cash_flow' not in calculations:
        capex = data.get('inputs', {}).get('capital_spending')
        if capex is not None and Decimal(capex) < 0:
            blockers['capital_spending'] = 'Saved capex is negative. Check the filing sign convention.'
    blockers['per_share_value'] = (
        'Cash-flow capitalization needs a reviewed equity bridge and dated share count before a per-share comparison.'
        if 'low_cash_flow_capitalization' in calculations
        else 'No supported cash-flow value case and reviewed per-share calculation were saved.'
    )
    blockers['release_view'] = 'A supported per-share estimate and dated reference close are both required.'
    if any('base' in method for method in data.get('decision_valuations', {}).values()):
        blockers.pop('per_share_value', None)
        blockers.pop('release_view', None)
    return blockers


def render(data):
 lines=['## Worksheet','',f"Reporting mode: {data['mode']}. Quarter and year-to-date amounts are not annual amounts.",'',
        '### Spinoff worksheet','', 'not applicable' if data['spinoff']=='not applicable' else 'See the saved seeker skill output; values are carried unchanged.','',
        '### Saved filing inputs','']
 if isinstance(data['spinoff'],dict):
  details=[]
  for name in ('parent_name','parent_cik','distribution_ratio','record_date','distribution_date','shares_at_separation','insider_percent','equity_awards'):
   fact=data['spinoff'].get('facts',{}).get(name);value=fact.get('value') if fact else None
   details.append(f"- {name}: "+('unavailable' if value is None else str(value))+' [source: skill/seeker_output.txt; carried unchanged from saved seeker evidence]')
  location=lines.index('### Saved filing inputs');lines[location:location]=details+['']
 for name,value in data['inputs'].items():
  s=data['sources'][name]
  if s.get('kind')=='user_input':lines.append(f"- {name}: {value} {s['unit']} [source: {s['file']}; user input, not an SEC fact or market close]")
  else:lines.append(f"- {name}: {value} {s['unit']} [source: {s['file']}; {s['tag']}; accession={s['accession']}; start={s.get('start')}; end={s['end']}]")
 lines+=['','### Python calculations','']
 for name,row in data['calculations'].items():lines.append(f"- {name}: {row['arithmetic']} {row['unit']}")
 lines+=['','### Unavailable inputs','']+[f'- {name}: unavailable — {reason}' for name,reason in data['unavailable'].items()]
 lines+=['',data['limitations']]
 if 'decision_valuations' in data:
  from .valuation import render
  lines+=['',*render(data['decision_valuations'])]
 return '\n'.join(lines)+'\n'

def run(saved_team_output):
 saved_team_output=Path(saved_team_output).resolve()
 if saved_team_output.name!='worksheet_input.json' or saved_team_output.parent.name!='team':raise ValueError('Worksheet requires the completed team pipeline output')
 root=saved_team_output.parent.parent;join=json.loads(saved_team_output.read_text())
 report=join['verified_report']
 if join['facts']!='facts.json' or report not in ('verified_report.md','evidence_report.md') or not (saved_team_output.parent/report).is_file():raise ValueError('Invalid team worksheet join')
 if (root/'inputs/lab07/reviewed.md').exists():
  from .reviewed import run
  return run(root)
 data=compute(root/'team',join['rules'],join['spinoff']);folder=root/'worksheet';folder.mkdir(exist_ok=True)
 put(folder/'worksheet.json',data);(folder/'worksheet.md').write_text(render(data));return data
