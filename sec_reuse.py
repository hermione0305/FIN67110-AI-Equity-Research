"""Seed only one issuer's saved SEC inputs; credentials are never copied."""
import argparse,hashlib,json
from pathlib import Path
from urllib.parse import urlparse
import requests


def filing_path(folder,cik,url,filename):
    path=(folder/filename).resolve()
    if not path.is_relative_to(folder):raise ValueError('SEC cache file escapes saved input folder.')
    parsed=urlparse(url)
    if (parsed.scheme!='https' or parsed.netloc!='www.sec.gov'
            or not parsed.path.startswith(f'/Archives/edgar/data/{cik}/')):
        raise ValueError('SEC document cache belongs to another issuer or origin.')
    return path


def build_manifest(folder):
    """Index filing files already supplied on disk. Does not retrieve URLs."""
    folder=Path(folder).resolve()
    company=json.loads((folder/'company.json').read_text(encoding='utf-8'))
    cik=str(int(company.get('cik') or company['cik_str']))
    mapping=json.loads((folder/'filing_files.json').read_text(encoding='utf-8'))
    if not isinstance(mapping,dict) or not mapping:
        raise ValueError('filing_files.json must map SEC filing URLs to saved relative paths.')
    records=[]
    for url,filename in sorted(mapping.items()):
        path=filing_path(folder,cik,url,filename)
        records.append({'url':url,'file':filename,'status':200,
                        'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    from spinoff_seeker.resume import atomic_json
    destination=folder/'sec_cache_manifest.json'
    atomic_json(destination,records)
    return destination


def seed(client,folder,ticker):
    folder=Path(folder).resolve();company=json.loads((folder/'company.json').read_text())
    if company['ticker'].upper()!=ticker.upper():raise ValueError('Saved SEC inputs belong to another ticker.')
    cik=str(int(company.get('cik') or company['cik_str']));log=[]
    def add(url,data,path,kind):
        response=requests.Response();response.status_code=200;response.url=url
        response._content=data;response.encoding='utf-8';client.cache[url]=response
        log.append({'url':url,'source':str(path),'reuse_kind':kind,'sha256':hashlib.sha256(data).hexdigest()})
    add('https://www.sec.gov/files/company_tickers.json',json.dumps({'0':company}).encode(),folder/'company.json','saved single-issuer identity; not a refreshed market ticker list')
    listings=folder/'filings.json'
    if listings.exists():
        rows=json.loads(listings.read_text());keys={k for r in rows for k in r}
        data={'name':company['title'],'filings':{'recent':{k:[r.get(k) for r in rows] for k in keys},'files':[]}}
        add(f'https://data.sec.gov/submissions/CIK{int(cik):010d}.json',json.dumps(data).encode(),listings,'reconstructed from the saved complete filing-history metadata')
    facts=folder/'companyfacts_raw.json'
    if facts.exists():
        data=facts.read_bytes()
        if str(json.loads(data)['cik']).lstrip('0')!=cik:raise ValueError('Saved facts CIK differs from saved identity.')
        add(f'https://data.sec.gov/api/xbrl/companyfacts/CIK{int(cik):010d}.json',data,facts,'saved SEC company facts')
    manifest=folder/'sec_cache_manifest.json'
    if manifest.exists():
        for item in json.loads(manifest.read_text()):
            url=item['url']
            path=filing_path(folder,cik,url,item['file'])
            data=path.read_bytes()
            if item['status']!=200 or hashlib.sha256(data).hexdigest()!=item['sha256']:raise ValueError('Saved SEC response failed its status/checksum check.')
            add(url,data,path,'checksum-validated saved SEC response')
    client.reuse_log=log

if __name__=='__main__':
    parser=argparse.ArgumentParser(description='Build a checksum manifest from locally saved SEC files.')
    parser.add_argument('folder',type=Path,help='Local SEC packet with company.json and filing_files.json')
    print(build_manifest(parser.parse_args().folder))
