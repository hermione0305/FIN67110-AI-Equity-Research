"""Bounded replay of one CIK's recently cached filing folders, not a live scan."""
import argparse
from datetime import datetime
import hashlib
import json
import multiprocessing
from pathlib import Path
import queue
import time
from urllib.parse import urlparse
from uuid import uuid4
from .seeker import SecClient,ROOT,read_filing,put


class SavedClient:
    def __init__(self,source,fallback=None):
        self.cache=Path(source)/'edgar_cache';self.fallback=fallback
        self.lookup={}
        for r in json.loads((self.cache/'manifest.json').read_text()):
            path=self.cache/(r.get('cache_key') or hashlib.sha256(r['url'].encode()).hexdigest())
            self.lookup[r['url']]=path
            self.lookup[r.get('requested_url',r['url'])]=path
    def get(self,url):
        path=self.lookup.get(url)
        if path and path.is_file():return path.read_bytes()
        if self.fallback:return self.fallback.get(url)
        raise ValueError('Not cached (no network request made): '+url)
    def text(self,url):return self.get(url).decode('utf-8',errors='replace')
    def json(self,url):return json.loads(self.text(url))


def cached_filings(source,cik,limit):
    """Only form-index URLs for this CIK; preserve cache access order."""
    from bs4 import BeautifulSoup
    source=Path(source);client=SavedClient(source);found={}
    manifest=json.loads((source/'edgar_cache/manifest.json').read_text())
    for item in manifest:
        url=item['url'];path=urlparse(url).path
        if not path.startswith(f'/Archives/edgar/data/{int(cik)}/') or not path.endswith(('-index.html','-index.htm')):continue
        found[url]=None
    result=[]
    for url in list(found)[-limit:]:
        soup=BeautifulSoup(client.text(url),'html.parser')
        filing_date=None
        for head in soup.select('.infoHead'):
            if head.get_text(strip=True)=='Filing Date':
                content=head.find_next_sibling(class_='info')
                if content:filing_date=content.get_text(strip=True)
        kinds=[]
        for tr in soup.select('table.tableFile tr'):
            cells=tr.find_all('td')
            if len(cells)>=4:
                kind=cells[3].get_text(strip=True)
                if kind and not kind.startswith('EX-') and kind not in {'GRAPHIC','XML','ZIP'}:kinds.append(kind)
        accession=Path(urlparse(url).path).name.split('-index.')[0]
        if not filing_date or not kinds:raise ValueError('Cannot establish filing form/date from saved index '+url)
        result.append({'cik':str(int(cik)),'accession':accession,'form':kinds[0],'date':filing_date})
    return result


def worker(source,row,folder,fetch_missing,out):
    started=time.perf_counter();folder=Path(folder);folder.mkdir(exist_ok=True)
    fallback=None
    try:
        if fetch_missing:
            from dotenv import dotenv_values
            fallback=SecClient(dotenv_values(ROOT/'.env').get('SEC_USER_AGENT',''),folder/'new_edgar_cache')
            # Serial subprocesses must not reset the inter-request spacing.
            fallback.last=time.monotonic()
        docs=read_filing(SavedClient(source,fallback),row,folder)
        result={'status':'completed','documents':len(docs),'text_characters':sum(len(d['text']) for d in docs)}
    except Exception as exc:
        result={'status':'incomplete_cache' if 'Not cached' in str(exc) else 'error','error':str(exc),
                'documents_saved':len(list(folder.glob('*.json')))}
    result.update({'filing':row,'elapsed_seconds':round(time.perf_counter()-started,6)})
    out.put(result)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('cik',type=int)
    parser.add_argument('--saved-run',type=Path,required=True)
    parser.add_argument('--max-filings',type=int,default=3)
    parser.add_argument('--timeout',type=int,default=20,help='Hard wall-clock limit per filing, in seconds')
    parser.add_argument('--fetch-missing',action='store_true',help='Fetch only missing documents of the selected filing folders; save in new diagnostic')
    parser.add_argument('--output',type=Path,default=ROOT/'spinoff_runs')
    args=parser.parse_args(argv)
    if args.cik<1 or not 1<=args.max_filings<=10 or not 1<=args.timeout<=60:parser.error('Use a positive CIK, 1–10 filings and 1–60 seconds per filing.')
    rows=cached_filings(args.saved_run,args.cik,args.max_filings)
    if not rows:parser.error('No filing indexes for this CIK in the saved cache.')
    stamp=datetime.now().astimezone().strftime('%Y-%m-%d_%H-%M-%S_%f%z')
    folder=args.output/('cik_diagnostic_'+stamp+'_'+uuid4().hex[:10]);folder.mkdir(parents=True)
    context=multiprocessing.get_context('spawn');results=[]
    for i,row in enumerate(rows,1):
        print(f"Filing {i}/{len(rows)}: CIK {args.cik}, {row['form']} {row['accession']} (limit {args.timeout}s)",flush=True)
        out=context.Queue();process=context.Process(target=worker,args=(str(args.saved_run),row,str(folder/row['accession']),args.fetch_missing,out))
        process.start();process.join(args.timeout)
        if process.is_alive():
            process.terminate();process.join(2)
            if process.is_alive():process.kill();process.join()
            result={'status':'timeout','filing':row,'error':f'Exceeded {args.timeout} seconds; no data silently omitted.'}
        else:
            try:result=out.get(timeout=2)
            except queue.Empty:result={'status':'error','filing':row,'error':f'Worker exited {process.exitcode} without a result.'}
        out.close();results.append(result);print(json.dumps(result),flush=True)
        put(folder/'diagnostic.json',{'cik':str(args.cik),'saved_run':str(args.saved_run),'max_filings':args.max_filings,
             'per_filing_timeout':args.timeout,'network_allowed':args.fetch_missing,'results':results,
             'scope':'Selected filing HTML/document parsing only; not a complete CIK review or full spinoff screen.'})
    print('Diagnostic: '+str((folder/'diagnostic.json').resolve()))
    return 0 if all(r['status']=='completed' for r in results) else 1

if __name__=='__main__':raise SystemExit(main())
