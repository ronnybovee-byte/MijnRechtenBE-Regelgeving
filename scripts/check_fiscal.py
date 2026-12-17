import hashlib,json,datetime,urllib.request,re
from pathlib import Path
from html.parser import HTMLParser
class Parser(HTMLParser):
    def __init__(self):
        super().__init__(); self.skip=0; self.parts=[]
    def handle_starttag(self,tag,attrs):
        if tag in ('script','style'): self.skip+=1
    def handle_endtag(self,tag):
        if tag in ('script','style'): self.skip=max(0,self.skip-1)
    def handle_data(self,data):
        if not self.skip: self.parts.append(data)
urls={'belasting':'https://financien.belgium.be/nl/particulieren/belastingaangifte/tarieven-belastbaar-inkomen/tarieven','pensioensparen':'https://financien.belgium.be/nl/particulieren/belastingvoordelen/pensioensparen','woonbonus':'https://www.vlaanderen.be/woonbonus'}
p=Path('public/fiscale_bronstatus.json'); old=json.loads(p.read_text()) if p.exists() else {}; result={'schema':1,'checkedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':{}}
for key,url in urls.items():
    prior=old.get('sources',{}).get(key,{}); item=dict(prior, url=url)
    try:
        req=urllib.request.Request(url,headers={'User-Agent':'FinVista fiscal source monitor/1.0'})
        with urllib.request.urlopen(req,timeout=30) as r: data=r.read(4000001)
        if len(data)>4000000: raise ValueError('Response too large')
        parser=Parser(); parser.feed(data.decode('utf-8',errors='replace')); body=re.sub(r'\s+',' ',' '.join(parser.parts)).strip()
        if len(body)<100: raise ValueError('Insufficient text')
        digest=hashlib.sha256(body.encode()).hexdigest(); baseline=prior.get('baselineHash',digest)
        item.update(hash=digest,baselineHash=baseline,status='review' if digest!=baseline else 'unchanged' if prior else 'baseline',lastSuccess=result['checkedAt']); item.pop('error',None)
    except Exception as e: item.update(status='error',error=str(e))
    result['sources'][key]=item
p.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
