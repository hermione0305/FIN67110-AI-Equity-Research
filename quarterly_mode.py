"""Conservative selected-10-Q facts. Exact accession/contexts, never annualized."""
from copy import deepcopy
from datetime import date
import re
from bs4 import BeautifulSoup


def contexts_from_html(html, cik):
    page=BeautifulSoup(html,'html.parser');contexts={}
    for node in page.find_all(lambda t:t.name.lower().endswith(':context')):
        if node.find(lambda t:t.name.lower().endswith((':segment',':scenario'))):continue
        def value(local):
            tag=node.find(lambda t:t.name.lower().endswith(':'+local))
            return tag.get_text(strip=True) if tag else None
        identifier=value('identifier')
        if not identifier or identifier.lstrip('0')!=str(cik).lstrip('0'):continue
        start,end,instant=value('startdate'),value('enddate'),value('instant')
        if end or instant:contexts[node.get('id')]=(start,end or instant)
    return contexts


def extract_quarterly_facts(raw,cik,filing,html):
    from equity_desk import CONCEPTS,SEC
    if filing['form']!='10-Q':raise ValueError('Quarterly mode requires an original 10-Q.')
    if str(raw.get('cik',cik)).lstrip('0')!=str(cik).lstrip('0'):raise ValueError('Company facts CIK differs from selected filing.')
    acc,end=filing['accessionNumber'],filing.get('reportDate');contexts=contexts_from_html(html,cik)
    observed=set(contexts.values());warnings=[]
    def candidates(tag,unit,duration):
        return [r for r in raw.get('facts',{}).get('us-gaap',{}).get(tag,{}).get('units',{}).get(unit,[])
                if r.get('accn')==acc and r.get('form')=='10-Q' and (r.get('start'),r.get('end')) in observed
                and bool(r.get('start'))==duration]
    # Period boundaries come from original, non-dimensional XBRL contexts.
    # A 60–120-day duration is classified as a quarter only when the actual
    # filing explicitly labels a three-month or 12–14-week reporting column.
    text=BeautifulSoup(html,'html.parser').get_text(' ',strip=True)
    explicit = bool(re.search(
        r'\b(?:three\s+months|(?:twelve|thirteen|fourteen|12|13|14)\s+weeks)\s+ended\b'
        r'|\b(?:twelve|thirteen|fourteen|12|13|14)\s+and\s+'
        r'(?:2[4-9]|3[0-9]|4[01])[-\s]+week\s+periods\s+(?:then\s+)?ended\b',
        text, re.I,
    ))
    def days(pair):return (date.fromisoformat(pair[1])-date.fromisoformat(pair[0])).days+1
    # Revenue/EPS/operating/net-income contexts establish periods, not every
    # historical contract date in the XBRL header. No unknown tags are guessed.
    period_pairs=set()
    for name in ('revenue','operating_income','net_income','diluted_eps'):
        unit,duration,tags=CONCEPTS[name]
        for tag in tags:
            period_pairs.update((r['start'],r['end']) for r in candidates(tag,unit,True))
    quarters={p for p in period_pairs if p[1]==end and 60<=days(p)<=120} if explicit else set()
    quarter=next(iter(quarters)) if len(quarters)==1 else None
    if not quarter:warnings.append('Quarter boundaries unavailable or ambiguous in selected 10-Q contexts; no duration is inferred.')
    previous={p for p in period_pairs if quarter and 60<=days(p)<=120
              and 300<=(date.fromisoformat(end)-date.fromisoformat(p[1])).days<=400
              and abs(days(p)-days(quarter))<=7}
    prior=next(iter(previous)) if len(previous)==1 else None
    ytds={p for p in period_pairs if p[1]==end and days(p)>120}
    # In Q1 the same explicitly reported interval is both quarter and YTD.
    ytd=next(iter(ytds)) if len(ytds)==1 else quarter if not ytds and filing.get('fp')=='Q1' else None
    priorytds={p for p in period_pairs if ytd and days(p)>120
               and 300<=(date.fromisoformat(end)-date.fromisoformat(p[1])).days<=400 and abs(days(p)-days(ytd))<=7}
    prior_ytd=next(iter(priorytds)) if len(priorytds)==1 else prior if ytd==quarter else None
    def period(pair):return {'start':pair[0],'end':pair[1],'cik':cik} if pair else None
    result={'mode':'quarterly','cik':cik,'entity_name':raw.get('entityName'),'fiscal_year':None,
            'selected_filing':deepcopy(filing),'current_period':period(quarter) or {'start':None,'end':end,'cik':cik},
            'prior_period':period(prior),'ytd_current_period':period(ytd),'ytd_prior_period':period(prior_ytd),
            'period_keys':['current','prior','ytd_current','ytd_prior'],'concepts':{},'warnings':warnings,
            'selection_policy':'Selected 10-Q accession only; exact non-dimensional filing context start/end and units. Quarter and YTD are separate; ambiguous/missing facts unavailable. No annualization or custom-tag inference.'}
    periods={'current':quarter,'prior':prior,'ytd_current':ytd,'ytd_prior':prior_ytd}
    for name,(unit,duration,tags) in CONCEPTS.items():
        concept={'selected_tag':None,'latest_available_end':None}
        valid=[(tag,candidates(tag,unit,duration)) for tag in tags]
        # Tie order stays the published allowlist. The selected accession and
        # exact intervals, not a newer filing or an annual observation, govern.
        tag,rows=next(((t,rs) for t,rs in valid if any((r.get('start'),r['end'])==quarter if duration else r['end']==end for r in rs)),(None,[]))
        concept['selected_tag']='us-gaap:'+tag if tag else None
        for key,pair in periods.items():
            matches=[r for r in rows if pair and r['end']==pair[1] and (not duration or r['start']==pair[0])]
            distinct={(r['val'],r.get('start'),r['end'],r['accn']) for r in matches}
            row=deepcopy(matches[0]) if len(distinct)==1 else None
            if row:row.update(tag='us-gaap:'+tag,unit=unit,filing_url=f'{SEC}/Archives/edgar/data/{int(cik)}/{acc.replace("-","")}/{acc}-index.html',period_kind='quarter' if key in ('current','prior') else 'year-to-date')
            concept[key]=row
        # A YTD-only concept is retained in its own lane without borrowing it
        # for the quarter (notably operating cash flow and capex).
        for key,pair in periods.items():
            if concept[key] is not None or not pair:continue
            for t,rs in valid:
                matches=[r for r in rs if r['end']==pair[1] and (not duration or r['start']==pair[0])]
                if len({r['val'] for r in matches})!=1:continue
                row=deepcopy(matches[0]);row.update(tag='us-gaap:'+t,unit=unit,filing_url=f'{SEC}/Archives/edgar/data/{int(cik)}/{acc.replace("-","")}/{acc}-index.html',period_kind='quarter' if key in ('current','prior') else 'year-to-date');concept[key]=row
                if concept['selected_tag'] is None:concept['selected_tag']='us-gaap:'+t
                break
        result['concepts'][name]=concept
    return result


def quarter_sections(text):
    lines=text.splitlines()
    def ranges(pattern,stop):
        starts=[i for i,line in enumerate(lines) if re.match(pattern,line,re.I) and '|' not in line]
        pairs=[(i,next((j for j in range(i+1,len(lines)) if re.match(stop,lines[j],re.I)),len(lines))) for i in starts]
        return list(range(*max(pairs,key=lambda p:sum(len(s) for s in lines[p[0]:p[1]])))) if pairs else []
    business=ranges(r'^Note\s+1[.\s].*(?:business|organization|presentation)',r'^Note\s+2[.\s]')
    mda=ranges(r'^Item\s+2[.\s].*Management',r'^Item\s+3[.\s]')
    return business,mda


def populate_bundle(bundle,desk):
    """Keep selected 10-Q facts and the newest earnings release in separate lanes."""
    import json
    from equity_desk import CONCEPTS,save_json,release_lines
    from research_roles import line_record,fact_record,ratio_record,RATIO_INPUTS
    from quarterly_evidence import QUARTER_IDS
    folder=desk.folder();facts=desk.facts();filing=desk.selections()['10-Q'];acc=filing['accessionNumber']
    text=(folder/'10-Q.txt').read_text();lines=text.splitlines();business,mda=quarter_sections(text)
    bundle.add('facts',{'source_id':'identity:subject','kind':'identity','quote':'Subject: '+desk.company()['title']+'; ticker='+desk.args.ticker+'; mode=quarterly; selected filing='+acc})
    for group,indexes in [('business',business),('mda',mda)]:
        for i in indexes:bundle.add(group,line_record('10-Q',lines,i,acc,filing['reportDate']))
        if not indexes:
            bundle.add(group,{'source_id':'missing:'+group,'kind':'missing','value':None,'quote':'Required '+group+' section is not identifiable in the selected 10-Q; unavailable.'})
    bundle.add_facts('subject',facts,'facts')
    bundle.add('price',{'source_id':'input:price','kind':'price','value':desk.args.price,'quote':'User price; quarterly EPS is not an annual or trailing P/E denominator.','filing':'user input, not an SEC filing','period_end':desk.stamp})
    calculations=json.loads((folder/'calculations.json').read_text())
    for name,result in calculations.items():
        inputs=[f'fact:subject:{concept}:{period}' for concept,period in RATIO_INPUTS[name]]
        if name=='price_to_earnings':inputs.append('input:price')
        record=ratio_record('subject',name,result,bundle.sources,inputs,facts['current_period']['end'])
        if result['value'] is None:record['quote']=name+': '+result['arithmetic']
        bundle.add('ratios',record);bundle.required_metrics.append(record['source_id'])
    quarter={}
    earnings=desk.selections().get('8-K',{})
    if earnings.get('release_url'):
        release=desk.release();release_rows=release.splitlines()
        matches=release_lines(release)
        release_indices=set()
        for entries in matches.values():
            for entry in entries:
                release_indices.add(int(entry['line'])-1)
                for label in entry.get('period_labels',[]):
                    release_indices.update(i for i,line in enumerate(release_rows) if line==label)
        for i in sorted(release_indices):
            bundle.add('release',line_record('earnings_release_99_1',release_rows,i,
                                             earnings['accessionNumber'],earnings.get('reportDate')))
        from quarterly_evidence import quarter_records
        currency=(facts['concepts']['revenue'].get('current') or {}).get('unit')
        quarter=quarter_records(release,matches,earnings['accessionNumber'],currency)
        for record in quarter.values():
            bundle.add('quarter',record)
        latest=quarter.get(QUARTER_IDS[0],{})
        prior=quarter.get(QUARTER_IDS[1],{})
        eps=quarter.get(QUARTER_IDS[2],{})
        if all(row.get('value') is not None for row in (latest,prior,eps)):
            bundle.release_period={'status':'resolved','basis':'Latest-quarter period parsed from the SEC-filed Item 2.02 Exhibit 99.1; 10-Q XBRL remains a separate earlier-period lane.',
                'form':'8-K Exhibit 99.1','accession':earnings['accessionNumber'],
                'accepted_at':earnings.get('accepted'),'report_date':earnings.get('reportDate'),
                'period_end':latest.get('period_end'),'duration':latest.get('duration'),
                'current_revenue_id':QUARTER_IDS[0],'prior_comparable_revenue_id':QUARTER_IDS[1],
                'quarter_growth_id':QUARTER_IDS[3],'gaap_diluted_eps_id':QUARTER_IDS[2]}
        else:
            bundle.release_period={'status':'unavailable','reason':'The selected latest earnings release did not establish comparable quarterly revenue and GAAP diluted EPS; no 10-Q substitution is allowed.'}
    else:
        for key,name,period in [(QUARTER_IDS[0],'revenue','current'),(QUARTER_IDS[1],'revenue','prior'),(QUARTER_IDS[2],'diluted_eps','current')]:
            record=fact_record('subject',name,period,facts['concepts'][name][period]);record['source_id']=key
            bundle.add('quarter',record);quarter[key]=record
        growth=ratio_record('subject','quarter_revenue_growth_pct',calculations['revenue_growth_pct'],bundle.sources,
                            [QUARTER_IDS[0],QUARTER_IDS[1]],facts['current_period']['end'])
        bundle.add('quarter',growth);quarter[growth['source_id']]=growth
        bundle.add('release',{'source_id':'missing:release','kind':'missing','value':None,
            'quote':'No selected latest Item 2.02 earnings release was available; the 10-Q data remain labeled by their own period.'})
    bundle.required_quarter_metrics=list(QUARTER_IDS)
    bundle.required_metrics.extend(key for key in QUARTER_IDS if key in quarter)
    bundle.required_metrics.append(QUARTER_IDS[3])
    save_json(folder/'quarterly_facts.json',quarter)
    bundle.required_quarter_metrics=list(QUARTER_IDS);save_json(folder/'quarterly_facts.json',quarter)
    bundle.additional_documents=[]
    peers_path=folder/'peers.json'
    for ticker,peer in (json.loads(peers_path.read_text()) if peers_path.exists() else {}).items():
        if 'facts' not in peer:
            bundle.add('peers',{'source_id':'peer_error:'+ticker,'kind':'missing','value':None,'quote':'Peer data unavailable: '+ticker});continue
        entity=peer['company']['cik'];bundle.entities[entity]=peer['facts'];bundle.add_facts(entity,peer['facts'],'peers')
        bundle.add('peers',{'source_id':'identity:'+entity,'kind':'identity','quote':'Peer: '+peer['company']['title']+'; ticker='+ticker+'; mode=quarterly; its own exact reporting dates apply.'})
        record=ratio_record(entity,'operating_margin_pct',peer['operating_margin_pct'],bundle.sources,
            [f'fact:{entity}:{name}:current' for name in ('operating_income','revenue')],peer['facts']['current_period']['end'])
        bundle.add('peers',record);bundle.required_metrics.append(record['source_id'])
        bundle.additional_documents.append({'document':f'peer_{entity}_10-Q','filing':peer['facts']['selected_filing']['accessionNumber'],'purpose':'Peer selected quarterly filing'})
    for entity,entity_facts in bundle.entities.items():
        path=folder/('companyfacts_raw.json' if entity=='subject' else f'peer_{entity}_companyfacts_raw.json');raw=json.loads(path.read_text())
        for name,(_,_,tags) in CONCEPTS.items():
            for tag in tags:
                definition=raw.get('facts',{}).get('us-gaap',{}).get(tag)
                if definition:
                    bundle.add('definitions',{'source_id':'definition:'+entity+':'+tag,'kind':'definition','tag':'us-gaap:'+tag,
                        'quote':definition.get('description',definition.get('label',tag)),
                        'filing':'SEC companyfacts taxonomy metadata','selected':entity_facts['concepts'][name]['selected_tag']=='us-gaap:'+tag})
    save_json(folder/'role_sources.json',bundle.sources);save_json(folder/'additional_filings_read.json',bundle.additional_documents)


def canonicalize_quarter_citations(output,sources,required):
    """Map identical saved fact aliases to required quarter IDs, never fix quotes."""
    from quote_matching import direct_quote_matches
    changes=[]
    fields=('kind','value','tag','period_start','period_end','filing','unit','quote')
    aliases={}
    for target in required:
        if not target.startswith('quarter:subject:'):continue
        old=target.replace('quarter:','fact:',1);a,b=sources.get(old),sources.get(target)
        if a and b and a.get('kind')=='fact' and a.get('value') is not None and all(a.get(k)==b.get(k) for k in fields):
            aliases[old]=target
    for part in output.get('parts',[]):
        for claim in part.get('claims',[]):
            for cite in claim.get('evidence',[]):
                key=cite.get('source_id');quote=cite.get('quote','')
                if key in aliases and direct_quote_matches(quote,sources[key]['quote']) and len(quote.strip())>=min(12,len(sources[key]['quote'].strip())):
                    cite['source_id']=aliases[key]
                    changes.append({'from':key,'to':aliases[key],'reason':'Identical saved value/tag/unit/period/accession and literal source quote.'})
    return changes
