"""Saved SEC inputs, dated LSEG observations, and bounded Form 4 coverage."""
from __future__ import annotations
import csv
from datetime import date,datetime,timedelta,timezone
from decimal import Decimal
import hashlib,json,re,shutil,time
from pathlib import Path
import xml.etree.ElementTree as ET
import requests

# Adapted from Joseph Huntine's completed worksheet workflow, commit
# 00b65aaa9387a82e80ad64a8bba830fd1605a5cb. Original market and Form 4 audits
# remain active; release cash is checked as two separately disclosed inputs.


def release_cash(folder):
    """Read the first balance-sheet column; never substitute a combined tag."""
    from quarterly_evidence import DATES, date_value
    folder=Path(folder)
    lines=(folder/'earnings_release_99_1.txt').read_text().splitlines()
    headings=[i for i,s in enumerate(lines) if s.strip()=='CONSOLIDATED BALANCE SHEETS']
    if len(headings)!=1:raise ValueError('Release balance-sheet heading is missing or ambiguous')
    start=headings[0]
    captions=[(i,s) for i,s in enumerate(lines[start:start+10],start)
              if re.search(r'(?i)thousands, except per share amounts',s) and len(DATES.findall(s))==2]
    if len(captions)!=1:raise ValueError('Release cash unit/date caption is missing or ambiguous')
    caption_i,caption=captions[0];dates=[date_value(m.group()) for m in DATES.finditer(caption)]
    if not all(dates) or dates[0]<=dates[1]:raise ValueError('Release cash column dates are not ordered')
    result={'end':dates[0].isoformat(),'prior_end':dates[1].isoformat(),'unit':'USD thousands','caption_line':caption_i+1,
            'caption':caption,'accession':read(folder/'selected_filings.json')['8-K']['accessionNumber']}
    for key,label in [('cash','Cash and cash equivalents'),('short_investments','Short-term investments')]:
        rows=[(i,s) for i,s in enumerate(lines[caption_i+1:caption_i+12],caption_i+1) if s.split('|')[0].strip()==label]
        if len(rows)!=1:raise ValueError('Release cash row is missing or ambiguous: '+label)
        i,s=rows[0];tokens=re.findall(r'(?<![\w.])\d[\d,]*(?:\.\d+)?',s.split('|',1)[1])
        if len(tokens)!=2:raise ValueError('Release cash row does not establish exactly two values')
        result[key]={'line':i+1,'quote':s,'value':str(Decimal(tokens[0].replace(',','')))}
    result['sum_USD']=str((Decimal(result['cash']['value'])+Decimal(result['short_investments']['value']))*1000)
    return result


def read(path):return json.loads(Path(path).read_text(encoding='utf-8'))
def put(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def copy_seed(source,folder):
    source=Path(source).resolve();folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    names=['company.json','facts.json','selected_filings.json','filings.json','companyfacts_raw.json',
           'verification_facts.json','quarterly_facts.json']
    names += [p.name for p in source.glob('*.txt')]+[p.name for p in source.glob('*.html')]
    for name in dict.fromkeys(names):
        if (source/name).is_file():shutil.copyfile(source/name,folder/name)
    shutil.copyfile(source/'facts.json',folder/'team_facts_original.json')
    put(folder/'source_provenance.json',{'source_run':str(source),'files':{
        name:sha(source/name) for name in dict.fromkeys(names) if (source/name).is_file()}})


def select_fact(raw,tag,unit,accession,end,start=None):
    namespace,name=tag.split(':',1)
    rows=[r for r in raw.get('facts',{}).get(namespace,{}).get(name,{}).get('units',{}).get(unit,[])
          if r.get('accn')==accession and r.get('end')==end and r.get('start')==start]
    if not rows or len({str(r['val']) for r in rows})!=1:
        raise ValueError('Missing or ambiguous exact saved fact: '+tag+' '+str(start)+' '+end+' '+accession)
    return {**rows[0],'tag':tag,'unit':unit,
            'filing_url':f'https://www.sec.gov/Archives/edgar/data/{int(raw["cik"])}/{accession.replace("-","")}/{accession}-index.html'}


def supplement_facts(folder):
    folder=Path(folder);facts=read(folder/'facts.json');raw=read(folder/'companyfacts_raw.json');selected=read(folder/'selected_filings.json')
    period=facts['current_period']
    span=(date.fromisoformat(period['end'])-date.fromisoformat(period['start'])).days+1
    if facts.get('mode','annual')!='annual' or not 300<=span<=400:
        raise ValueError('Owner cash flow requires a saved annual period; quarterly amounts are never annualized')
    annual=facts['current_period'];quarter=selected['10-Q'];annual_acc=selected['10-K']['accessionNumber'];qacc=quarter['accessionNumber'];qend=quarter['reportDate']
    requested={
        'worksheet_depreciation':('us-gaap:Depreciation','USD',annual_acc,annual['end'],annual['start']),
        'worksheet_common_shares':('us-gaap:CommonStockSharesOutstanding','shares',qacc,qend,None),
        'worksheet_noncurrent_debt':('us-gaap:LongTermDebtNoncurrent','USD',qacc,qend,None),
        'worksheet_current_debt':('us-gaap:LongTermDebtCurrent','USD',qacc,qend,None),
    }
    preferred=raw.get('facts',{}).get('us-gaap',{}).get('PreferredStockSharesOutstanding',{}).get('units',{}).get('shares',[])
    preferred=[r for r in preferred if r.get('accn')==qacc and r.get('end')==qend]
    if preferred and any(Decimal(str(r['val']))>0 for r in preferred):
        requested.update({
            'worksheet_preferred_shares':('us-gaap:PreferredStockSharesOutstanding','shares',qacc,qend,None),
            'worksheet_preferred_liquidation_per_share':('us-gaap:PreferredStockLiquidationPreference','USD/shares',qacc,qend,None),
            'worksheet_preferred_carrying_value':('us-gaap:ConvertiblePreferredStockNonredeemableOrRedeemableIssuerOptionValue','USD',qacc,qend,None),
        })
    receipts={}
    for name,args in requested.items():
        row=select_fact(raw,*args)
        facts['concepts'][name]={'selected_tag':row['tag'],'current':row,'prior':None}
        receipts[name]={'tag':row['tag'],'unit':row['unit'],'start':row.get('start'),'end':row['end'],
                        'accession':row['accn'],'value':str(row['val'])}
    put(folder/'facts.json',facts);put(folder/'worksheet_fact_receipts.json',receipts)
    return facts


def audit_supplement(folder):
    folder=Path(folder);raw=read(folder/'companyfacts_raw.json');facts=read(folder/'facts.json')
    provenance=read(folder/'source_provenance.json')
    for name,digest in provenance['files'].items():
        target=folder/('team_facts_original.json' if name=='facts.json' else name)
        if sha(target)!=digest:raise ValueError('Saved original team evidence changed: '+name)
    original=read(folder/'team_facts_original.json')
    if any(facts['concepts'].get(k)!=v for k,v in original['concepts'].items()):
        raise ValueError('Original team financial facts were altered')
    for name,record in read(folder/'worksheet_fact_receipts.json').items():
        actual=select_fact(raw,record['tag'],record['unit'],record['accession'],record['end'],record.get('start'))
        saved=facts['concepts'][name]['current']
        if Decimal(str(actual['val']))!=Decimal(record['value']) or any(saved.get(k)!=actual.get(k) for k in ('val','tag','unit','start','end','accn')):
            raise ValueError('Worksheet supplemental fact differs from raw SEC input: '+name)


def market_snapshot(cache,folder,ticker,cutoff,sessions):
    import pandas_market_calendars as mcal
    cutoff=datetime.fromisoformat(cutoff);calendar=mcal.get_calendar('NASDAQ')
    schedule=calendar.schedule(start_date=cutoff.date()-timedelta(days=120),end_date=cutoff.date())
    completed=[(idx.date().isoformat(),row['market_close'].to_pydatetime()) for idx,row in schedule.iterrows()
               if row['market_close'].to_pydatetime()<cutoff]
    expected=completed[-sessions:]
    if len(expected)!=sessions:raise ValueError('Exchange calendar has insufficient completed sessions')
    cache=Path(cache);folder=Path(folder)
    request=read(cache/'request.json')
    if request['ticker']!=ticker or request['adjustments']!='unadjusted' or request['fields']!=['TRDPRC_1','ACVOL_UNS']:
        raise ValueError('LSEG receipt ticker, adjustment basis or fields disagree')
    with (cache/'lseg_daily_raw.csv').open(newline='',encoding='utf-8') as stream:
        reader=csv.DictReader(stream);date_key=reader.fieldnames[0];rows=list(reader)
    bydate={}
    for row in rows:
        day=row[date_key][:10]
        if day in bydate:raise ValueError('Duplicate date in LSEG daily file')
        bydate[day]=row
    bars=[]
    for day,close_time in expected:
        if day not in bydate:raise ValueError('LSEG omitted expected session '+day+'; no older-date fallback')
        row=bydate[day];close=Decimal(row['TRDPRC_1']);volume=Decimal(row['ACVOL_UNS'])
        if not close.is_finite() or close<=0 or not volume.is_finite() or volume<=0 or volume!=volume.to_integral_value():
            raise ValueError('Invalid close or volume for '+day)
        bars.append({'date':day,'close':str(close),'volume':str(volume),'regular_close':close_time.isoformat()})
    shutil.copyfile(cache/'lseg_daily_raw.csv',folder/'lseg_daily_raw.csv')
    shutil.copyfile(cache/'request.json',folder/'lseg_request.json')
    result={'ticker':ticker,'ric':request['ric'],'provider':'LSEG','price_field':'Close','provider_price_field':'TRDPRC_1',
        'provider_volume_field':'ACVOL_UNS','adjusted':False,'currency':'USD','cutoff':cutoff.isoformat(),
        'trading_date':bars[-1]['date'],'close':bars[-1]['close'],'regular_session_close':bars[-1]['regular_close'],
        'bars':bars,'calendar':'NASDAQ','calendar_sessions':[{'date':d,'regular_close':t.isoformat()} for d,t in expected],
        'raw_file':'lseg_daily_raw.csv','raw_sha256':sha(folder/'lseg_daily_raw.csv'),'request_file':'lseg_request.json',
        'source_url':'https://developers.lseg.com/en/api-catalog/lseg-data-platform/lseg-data-library-for-python/tutorials/content-tutorials/historical-pricing',
        'retrieved_at':request['retrieved_at'], 'retrieved_at_basis':request.get('retrieved_at_basis','Provider request receipt')}
    put(folder/'worksheet_reader.json',result)
    return result


def audit_market(folder,reader,sessions):
    folder=Path(folder)
    if sha(folder/reader['raw_file'])!=reader['raw_sha256']:raise ValueError('LSEG raw data checksum mismatch')
    request=read(folder/reader['request_file'])
    if request['ticker']!=reader['ticker'] or request['ric']!=reader['ric'] or request['adjustments']!='unadjusted':
        raise ValueError('Market request identity or adjustment mismatch')
    if reader.get('retrieved_at')!=request['retrieved_at'] or reader.get('retrieved_at_basis')!=request.get('retrieved_at_basis','Provider request receipt'):
        raise ValueError('Market retrieval timestamp or proxy basis differs from receipt')
    with (folder/reader['raw_file']).open(newline='',encoding='utf-8') as stream:
        rows=csv.DictReader(stream);key=rows.fieldnames[0];raw={r[key][:10]:r for r in rows}
    if len(reader['bars'])!=sessions or len(reader['calendar_sessions'])!=sessions:raise ValueError('Liquidity session window is incomplete')
    if [b['date'] for b in reader['bars']]!=[r['date'] for r in reader['calendar_sessions']]:raise ValueError('Observed dates disagree with exchange calendar')
    for bar,session in zip(reader['bars'],reader['calendar_sessions']):
        if datetime.fromisoformat(session['regular_close'])>=datetime.fromisoformat(reader['cutoff']):raise ValueError('Market close is not strictly before filing cutoff')
        row=raw.get(bar['date'],{})
        if Decimal(row.get('TRDPRC_1','NaN'))!=Decimal(bar['close']) or Decimal(row.get('ACVOL_UNS','NaN'))!=Decimal(bar['volume']):raise ValueError('Printed market inputs differ from LSEG data')
    if reader['trading_date']!=reader['bars'][-1]['date'] or Decimal(reader['close'])!=Decimal(reader['bars'][-1]['close']):raise ValueError('Market close differs from the final liquidity bar')


def parse_form4(path,cik,start,end):
    root=ET.fromstring(Path(path).read_bytes())
    for element in root.iter():element.tag=element.tag.rsplit('}',1)[-1]
    if root.tag!='ownershipDocument' or int(root.findtext('./issuer/issuerCik','0'))!=int(cik):raise ValueError('Form 4 XML issuer identity mismatch')
    if root.findtext('documentType') not in ('4','4/A'):raise ValueError('Unexpected ownership document type')
    owners=[n.findtext('./reportingOwnerId/rptOwnerCik','') for n in root.findall('reportingOwner')]
    purchases=[]
    for transaction in root.findall('./nonDerivativeTable/nonDerivativeTransaction'):
        if transaction.findtext('./transactionCoding/transactionCode')!='P':continue
        day=transaction.findtext('./transactionDate/value','')
        if not start<=day<=end:continue
        acquired=transaction.findtext('./transactionAmounts/transactionAcquiredDisposedCode/value','')
        if acquired!='A':raise ValueError('Code P entry is not an acquisition')
        shares=Decimal(transaction.findtext('./transactionAmounts/transactionShares/value','NaN'))
        if not shares.is_finite() or shares<0:raise ValueError('Invalid purchased-share amount')
        price=transaction.findtext('./transactionAmounts/transactionPricePerShare/value')
        purchases.append({'owners':owners,'date':day,'security':transaction.findtext('./securityTitle/value',''),
                          'shares':str(shares),'price':price,
                          'direct_or_indirect':transaction.findtext('./ownershipNature/directOrIndirectOwnership/value','')})
    return purchases


def collect_insiders(folder,cutoff,user_agent,lookback=90):
    folder=Path(folder);company=read(folder/'company.json');cutoff=datetime.fromisoformat(cutoff)
    end=cutoff.date();start=end-timedelta(days=lookback);rows=read(folder/'filings.json')
    selected=[]
    for row in rows:
        if row['form'] not in ('4','4/A') or not str(start)<=row.get('filingDate','')<=str(end):continue
        accepted=datetime.fromisoformat(row['acceptanceDateTime'].replace('Z','+00:00'))
        if accepted>cutoff:continue
        if row['form']=='4/A':raise ValueError('Amended Form 4 needs explicit amendment reconciliation before completing insider totals')
        selected.append(row)
    records=[];seen=set();all_purchases=[];last=0;session=requests.Session();session.headers.update({'User-Agent':user_agent})
    for number,row in enumerate(selected,1):
        acc=row['accessionNumber'];filename='form4_'+acc.replace('-','')+'.xml';path=folder/filename
        url=f'https://www.sec.gov/Archives/edgar/data/{int(company["cik"])}/{acc.replace("-","")}/{Path(row["primaryDocument"]).name}'
        if not path.exists():
            time.sleep(max(0,.65-(time.monotonic()-last)));last=time.monotonic()
            response=session.get(url,timeout=(15,35));response.raise_for_status();path.write_bytes(response.content)
        purchases=parse_form4(path,company['cik'],str(start),str(end))
        for purchase in purchases:
            signature=json.dumps(purchase,sort_keys=True)
            if signature in seen:continue
            seen.add(signature);all_purchases.append({**purchase,'filing':acc,'document':filename,'url':url})
        records.append({'accession':acc,'file':filename,'url':url,'sha256':sha(path),'filing_date':row['filingDate'],
                        'acceptance_time':row['acceptanceDateTime'],'purchases':purchases})
        if number%10==0 or number==len(selected):print(f'Insider evidence: {number}/{len(selected)} Form 4 files checked',flush=True)
    result={'issuer_cik':company['cik'],'start':str(start),'end':str(end),'cutoff':cutoff.isoformat(),'lookback_days':lookback,
        'coverage':'All issuer-linked Form 4 filings in the saved complete submission history, filed in the stated window and accepted by cutoff. Non-derivative code P acquisitions only; code P can mean an open-market or private purchase.',
        'complete':True,'filings':records,'purchases':all_purchases,'filings_count':len(records),
        'purchases_count':len(all_purchases),'purchased_shares':str(sum((Decimal(p['shares']) for p in all_purchases),Decimal(0)))}
    put(folder/'insider_scan.json',result)
    return result


def audit_insiders(folder):
    folder=Path(folder);scan=read(folder/'insider_scan.json');found=[];seen=set()
    expected=[];cutoff=datetime.fromisoformat(scan['cutoff'])
    for row in read(folder/'filings.json'):
        if row['form'] in ('4','4/A') and scan['start']<=row.get('filingDate','')<=scan['end'] and datetime.fromisoformat(row['acceptanceDateTime'].replace('Z','+00:00'))<=cutoff:expected.append(row['accessionNumber'])
    if sorted(expected)!=sorted(r['accession'] for r in scan['filings']):raise ValueError('Insider scan omitted or added eligible saved filings')
    for row in scan['filings']:
        path=folder/row['file']
        if sha(path)!=row['sha256']:raise ValueError('Form 4 checksum changed')
        parsed=parse_form4(path,scan['issuer_cik'],scan['start'],scan['end'])
        if parsed!=row['purchases']:raise ValueError('Stored insider purchases differ from Form 4 XML')
        for purchase in parsed:
            signature=json.dumps(purchase,sort_keys=True)
            if signature not in seen:seen.add(signature);found.append(purchase)
    totals={'filings_count':len(scan['filings']),'purchases_count':len(found),
            'purchased_shares':str(sum((Decimal(p['shares']) for p in found),Decimal(0)))}
    for key,value in totals.items():
        if Decimal(str(scan[key]))!=Decimal(str(value)):raise ValueError('Insider total is not reproducible: '+key)
    return totals
