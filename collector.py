"""Private, incremental official document collector. Never writes the master."""
import base64, hashlib, json, os, re, time, unicodedata, csv, io, sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote, quote
from urllib.robotparser import RobotFileParser
from datetime import datetime, timezone
import requests
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parent
STATE=ROOT/'state'/'queue.json'
UA='PowerArchiveCollector/1.0'
MAX_BYTES=12*1024*1024
CDN={'ros-cdn.s3.ap-northeast-1.amazonaws.com','ros-cms-data.s3.ap-northeast-1.amazonaws.com','static.wixstatic.com','www.jimdo.com','image.jimcdn.com'}
BLOCK={'goodlift.info','www.goodlift.info'}
DOC=re.compile(r'\.(pdf|xlsx?|csv|zip)$',re.I)
RESULT=re.compile(r'結果|成績|リザルト|記録|ランキング|result|ranking|record|kekka|seiseki|kiroku|comp.?archive',re.I)
PAGE=re.compile(r'大会|競技会|過去|年度|archive|championship|competition|result|record|ranking|kekka|index|20[0-3][0-9]',re.I)
EXCLUDE=re.compile(r'要項|申込|エントリー|審判|規程|規則|entry|nomination|rules|申請|募集|申込書|会議|議事録|規約|ポリシー|privacy',re.I)

def norm(url):
    p=urlsplit(url); host=(p.hostname or '').lower()
    if p.scheme not in ('http','https') or not host or p.username or p.password or p.port not in (None,80,443): return ''
    if host in BLOCK: return ''
    # Keep query: signed or parameterized download links may be significant.
    return urlunsplit((p.scheme,host,quote(p.path or '/',safe="/%:@!$&'()*+,;=-._~"),quote(p.query,safe="%=&/:?+;,-._~"),''))

def year_of(text):
    s=unicodedata.normalize('NFKC',unquote(text)); years=re.findall(r'(?<!\d)(20[0-3]\d)',s)
    return max(map(int,years),default=0)

def document_type(data, url, ctype):
    if data.startswith(b'%PDF-'): return 'pdf'
    if data.startswith(bytes.fromhex('D0CF11E0A1B11AE1')): return 'xls'
    if data.startswith(b'PK\x03\x04'):
        import zipfile
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names=z.namelist()
                return 'xlsx' if '[Content_Types].xml' in names and 'xl/workbook.xml' in names else 'zip'
        except zipfile.BadZipFile: return ''
    if 'csv' in ctype.lower() or unquote(urlsplit(url).path).lower().endswith('.csv'):
        if b'\x00' not in data and not re.match(rb'\s*<',data[:100]):
            for encoding in ('utf-8-sig','cp932'):
                try:
                    rows=list(csv.reader(io.StringIO(data[:32768].decode(encoding))))
                    if len(rows)>1 and len(rows[0])>1: return 'csv'
                except (UnicodeError,csv.Error): pass
    return ''

def source_allowed(url, source, file=False):
    p=urlsplit(url); seed=urlsplit(source['url']); host=p.hostname
    if host in BLOCK: return False
    if host==seed.hostname or (host and seed.hostname and host.removeprefix('www.')==seed.hostname.removeprefix('www.')):
        return not source.get('prefix') or p.path.startswith(source['prefix'])
    return file and host in CDN

def links(html, url, source, depth):
    soup=BeautifulSoup(html,'html.parser'); out=[]
    for a in soup.find_all('a',href=True):
        try: target=norm(urljoin(url,a['href']))
        except ValueError: continue
        if not target or target==url: continue
        label=' '.join(a.stripped_strings)[:250]; path=unquote(urlsplit(target).path)
        context=label+' '+path
        # Do not inherit broad row text: results and entry documents often share a row.
        if EXCLUDE.search(context) and not RESULT.search(label): continue
        is_doc=bool(DOC.search(path))
        if is_doc:
            if not source_allowed(target,source,True): continue
            if RESULT.search(context) or (not EXCLUDE.search(context) and RESULT.search(unquote(url))):
                out.append((target,'file',label,depth))
        elif depth<3 and source_allowed(target,source) and PAGE.search(context) and not EXCLUDE.search(context):
            if not re.search(r'\.(jpe?g|png|gif|svg|css|js|mp4|webp)$',path,re.I):
                out.append((target,'page',label,depth+1))
        elif source_allowed(target,source,True) and RESULT.search(label):
            out.append((target,'file',label,depth))
    return out

class Fetcher:
    def __init__(self): self.s=requests.Session(); self.s.headers['User-Agent']=UA; self.robots={}; self.last={}
    def throttle(self,host,delay=2):
        wait=delay-(time.monotonic()-self.last.get(host,0));
        if wait>0: time.sleep(wait)
        self.last[host]=time.monotonic()
    def allowed(self,url):
        p=urlsplit(url); origin=f'{p.scheme}://{p.netloc}'
        if origin not in self.robots:
            self.throttle(p.netloc)
            r=self.s.get(origin+'/robots.txt',timeout=(5,10),allow_redirects=False,stream=True)
            with r:
                if r.status_code in (404,410): self.robots[origin]=(None,2)
                elif r.status_code==200:
                    raw=next(r.iter_content(512*1024),b''); rp=RobotFileParser(); rp.parse(raw.decode('utf-8',errors='replace').splitlines()); self.robots[origin]=(rp,max(2,rp.crawl_delay(UA) or rp.crawl_delay('*') or 2))
                else: raise RuntimeError(f'robots確認不能 HTTP {r.status_code}')
        rp,delay=self.robots[origin]
        if rp and not rp.can_fetch(UA,url): raise PermissionError('robots.txtで拒否')
        if delay>30: raise RuntimeError('crawl-delayが長いため手動確認')
        self.throttle(p.netloc,delay)
    def get(self,url,source,kind,headers=None):
        for _ in range(5):
            if not source_allowed(url,source,kind=='file'): raise PermissionError('許可範囲外リダイレクト')
            self.allowed(url)
            with self.s.get(url,headers=headers or {},timeout=(5,12),allow_redirects=False,stream=True) as r:
                if r.status_code in (301,302,303,307,308):
                    url=norm(urljoin(url,r.headers.get('Location','')))
                    if not url: raise RuntimeError('無効な転送先')
                    continue
                if r.status_code==304: return 304,b'',url,dict(r.headers)
                if r.status_code!=200: raise RuntimeError(f'HTTP {r.status_code}')
                buf=bytearray()
                for chunk in r.iter_content(65536):
                    buf.extend(chunk)
                    if len(buf)>MAX_BYTES: raise RuntimeError('12MiB超・手動取得')
                return 200,bytes(buf),url,dict(r.headers)
        raise RuntimeError('転送上限')

def bridge(payload):
    url=os.environ.get('DRIVE_BRIDGE_URL',''); token=os.environ.get('DRIVE_BRIDGE_TOKEN','')
    if not url.startswith('https://script.google.com/macros/s/') or not url.endswith('/exec') or len(token)<32: raise RuntimeError('Drive連携未設定')
    try:
        r=requests.post(url,json={**payload,'token':token},timeout=(8,35)); r.raise_for_status(); out=r.json()
    except (requests.RequestException,ValueError): raise RuntimeError('Drive連携通信エラー') from None
    if not out.get('ok'): raise RuntimeError('Drive連携処理失敗: '+str(out.get('error','unknown'))[:120])
    return out

def save(state):
    STATE.parent.mkdir(exist_ok=True); tmp=STATE.with_suffix('.tmp'); tmp.write_text(json.dumps(state,ensure_ascii=False,indent=1),encoding='utf-8'); tmp.replace(STATE)

def add(state,url,source,kind,label,depth,origin=''):
    if url in state:
        return
    state[url]={'source':source['name'],'seed':source['url'],'kind':kind,'label':label,'depth':depth,'origin':origin,'year':year_of(url+' '+label),'priority':source['priority'],'next':0,'state':'queued','failures':0}

def main():
    sources=json.loads((ROOT/'sources.json').read_text()); by_seed={s['url']:s for s in sources}
    state=json.loads(STATE.read_text()) if STATE.exists() else {}; now=time.time()
    # Legacy inventory is read-only. Do not trust old paths as proof of actual files for new writes.
    legacy=bridge({'op':'legacy'})['rows']; legacy_by_url={}
    for row in legacy:
        for k in ('url','final_url'):
            try: u=norm(row.get(k,''))
            except ValueError: u=''
            if u: legacy_by_url[u]=row
    for s in sources: add(state,norm(s['url']),s,'page',s['name'],0)
    save(state); fetcher=Fetcher(); start=time.monotonic(); n=0; downloaded=0
    # Bound every run; select due items fairly by age, with region/year priority for newly discovered links.
    while n<18 and time.monotonic()-start<75:
        due=[(u,x) for u,x in state.items() if x['next']<=time.time() and x['seed'] in by_seed]
        if not due: break
        def order(pair):
            u,x=pair; return (0 if x['kind']=='page' and x['depth']==0 else 1, x.get('last_checked',0)//86400, x['priority'], -x['year'], x['next'],u)
        url,x=min(due,key=order); source=by_seed[x['seed']]; n+=1; t=time.time()
        try:
            old=legacy_by_url.get(url)
            if x['kind']=='file' and old and not x.get('last_checked'):
                # Existing collector had saved this URL; check again in 14 days for corrected editions.
                x.update(state='legacy_saved_unverified',sha256=old['sha256'],legacy_path=old['saved_path'],last_checked=t,next=t+14*86400); continue
            conditional={}
            if x.get('sha256') and x.get('state')=='saved':
                if x.get('etag'): conditional['If-None-Match']=x['etag']
                if x.get('last_modified'): conditional['If-Modified-Since']=x['last_modified']
            status,raw,final,h=fetcher.get(url,source,x['kind'],conditional)
            if status==304: x.update(next=t+14*86400,last_checked=t,failures=0); continue
            fmt=document_type(raw,final,h.get('Content-Type',''))
            if fmt:
                sha=hashlib.sha256(raw).hexdigest(); filename=unquote(urlsplit(final).path.rsplit('/',1)[-1]) or ('result.'+fmt)
                if not filename.lower().endswith('.'+fmt): filename+='.'+fmt
                metadata={'url':url,'final_url':final,'source_page':x['origin'],'group':x['source'],'label':x['label'],'year_hint':x['year'] or '', 'sha256':sha,'name':filename,'format':fmt,'bytes':len(raw)}
                out=bridge({'op':'save','meta':metadata,'data':base64.b64encode(raw).decode()})
                x.update(state='saved',sha256=sha,drive_id=out['id'],final_url=final,etag=h.get('ETag',''),last_modified=h.get('Last-Modified',''),next=t+14*86400)
                downloaded+=int(out.get('created',False))
            elif x['kind']=='page' and (b'<html' in raw[:2048].lower() or 'html' in h.get('Content-Type','').lower()):
                for target,kind,label,depth in links(raw,final,source,x['depth']): add(state,target,source,kind,label,depth,final)
                x.update(state='scanned',next=t+(1 if x['depth']==0 else 7)*86400)
            else: raise RuntimeError('対応形式でない／HTMLや動的ページの可能性')
            x.update(failures=0,last_checked=t,error='')
        except Exception as exc:
            x['failures']+=1; x.update(state='review',error=str(exc)[:300],last_checked=t,next=t+min(30,2**min(x['failures'],5))*86400)
        finally: save(state)
    counts={}
    for x in state.values(): counts[x['state']]=counts.get(x['state'],0)+1
    summary={'utc':datetime.now(timezone.utc).isoformat(),'processed':n,'new_files':downloaded,'queue':counts,'master_writes':0}
    (ROOT/'state'/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8'); print(json.dumps(summary,ensure_ascii=False))

if __name__=='__main__': main()
