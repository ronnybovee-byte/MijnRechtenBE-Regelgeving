import datetime, difflib, hashlib, json, re, urllib.request
from pathlib import Path
from html.parser import HTMLParser

SOURCES = {
 'belasting': ['https://financien.belgium.be/nl/particulieren/belastingaangifte/tarieven-belastbaar-inkomen/tarieven'],
 'pensioensparen': ['https://financien.belgium.be/nl/particulieren/belastingvoordelen/pensioensparen'],
 'woonbonus': ['https://www.vlaanderen.be/belastingvermindering-voor-de-enige-en-eigen-woning-woonbonus','https://codex.vlaanderen.be/Portals/Codex/documenten/1024826.html'],
 'vervangingsinkomsten': ['https://financien.belgium.be/nl/particulieren/belastingaangifte/belastbaar_inkomen/beroepsinkomen'],
 'wib147': ['https://wetwetwet.be/nl/wib92/a/147'],
 'wib151': ['https://wetwetwet.be/nl/wib92/a/151'],
 'wib152': ['https://wetwetwet.be/nl/wib92/a/152'],
 'hervorming2026': ['https://refli.be/nl/lex/2026005724'],
}
class Parser(HTMLParser):
    def __init__(self):
        super().__init__(); self.skip=[]; self.parts=[]; self.main=[]; self.depth=0
    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','nav','footer','header','aside','noscript','svg'): self.skip.append(tag)
        if tag=='main': self.depth+=1
    def handle_endtag(self,tag):
        if self.skip and self.skip[-1]==tag: self.skip.pop()
        if tag=='main': self.depth=max(0,self.depth-1)
    def handle_data(self,data):
        if not self.skip:
            line=re.sub(r'\s+',' ',data).strip()
            if line:
                self.parts.append(line)
                if self.depth: self.main.append(line)

def fetch(url):
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 (compatible; FinVista fiscal monitor/2.0)','Accept':'text/html,application/xhtml+xml','Accept-Language':'nl-BE,nl;q=0.9'})
    with urllib.request.urlopen(req,timeout=30) as r: data=r.read(4000001)
    if len(data)>4000000: raise ValueError('Response too large')
    parser=Parser(); parser.feed(data.decode('utf-8',errors='replace'))
    body='\n'.join(parser.main if sum(map(len,parser.main))>=100 else parser.parts)
    if len(body)<100: raise ValueError('Insufficient text')
    return body

def digest(body): return hashlib.sha256(body.encode()).hexdigest()
def changes(before,after):
    a,b=before.splitlines(),after.splitlines()
    return [{'type':op,'before':a[i:j],'after':b[k:l]} for op,i,j,k,l in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if op!='equal']

def check(prior,urls,now,fetcher=fetch):
    item=dict(prior); attempts=[]; snapshots=dict(prior.get('snapshots',{}))
    pending=bool(prior.get('pendingReview') or prior.get('status')=='review')
    for url in urls:
        try: body=fetcher(url)
        except Exception as e:
            attempts.append({'url':url,'error':str(e)}); continue
        prev=snapshots.get(url,{})
        baseline=prev.get('baselineText',body)
        diff=changes(baseline,body)
        latest=changes(prev.get('text',body),body)
        pending=pending or bool(diff)
        snapshots[url]={'baselineText':baseline,'text':body,'baselineHash':digest(baseline),'hash':digest(body),'changes':diff,'latestChanges':latest,'lastSuccess':now}
        item.update(url=url,hash=digest(body),baselineHash=digest(baseline),lastSuccess=now,status='review' if pending else 'unchanged' if prev else 'baseline',pendingReview=pending,changes=diff,latestChanges=latest,snapshots=snapshots,attempts=attempts,lastAttempt=now,fallback=url!=urls[0])
        item.pop('error',None)
        return item
    item.update(status='error',error='; '.join(x['error'] for x in attempts),attempts=attempts,lastAttempt=now,pendingReview=pending,url=prior.get('url',urls[0]))
    return item

def main():
    p=Path('public/fiscale_bronstatus.json'); old=json.loads(p.read_text()) if p.exists() else {}
    now=datetime.datetime.now(datetime.timezone.utc).isoformat()
    result={'schema':1,'monitorVersion':3,'checkedAt':now,'sources':{key:check(old.get('sources',{}).get(key,{}),urls,now) for key,urls in SOURCES.items()}}
    tmp=p.with_suffix('.tmp'); tmp.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); tmp.replace(p)
    for key,item in result['sources'].items(): print(key,item['status'],item.get('url'),item.get('error',''))
if __name__=='__main__': main()
