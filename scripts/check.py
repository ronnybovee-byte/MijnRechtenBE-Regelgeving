import json, hashlib, re, urllib.request, datetime, pathlib
from html.parser import HTMLParser
ROOT=pathlib.Path(__file__).resolve().parents[1]/'public'
class Visible(HTMLParser):
 def __init__(self): super().__init__(); self.skip=0; self.parts=[]
 def handle_starttag(self,tag,attrs):
  if tag in ('script','style'): self.skip+=1
 def handle_endtag(self,tag):
  if tag in ('script','style'): self.skip=max(0,self.skip-1)
 def handle_data(self,data):
  if not self.skip: self.parts.append(data)
def main():
 path=ROOT/'source_status.json'; old=json.loads(path.read_text()) if path.exists() else {}; previous={x['url']:x for x in old.get('sources',[])}
 db=json.loads((ROOT/'rights_register.json').read_text()); urls=sorted({r[k] for t in db['topics'] for r in t['rights'] for k in ('source','additionalSource') if r.get(k,'').startswith('https://')}); results=[]
 for url in urls:
  prior=previous.get(url,{}); item={'url':url,'baseline':prior.get('baseline'),'pending':prior.get('pending',False)}
  try:
   with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'MijnRechtenBE source monitor/0.9'}),timeout=20) as response:
    raw=response.read(4000001)
    if len(raw)>4000000: raise ValueError('Response too large')
    parser=Visible(); parser.feed(raw.decode(response.headers.get_content_charset() or 'utf-8',errors='replace')); content=' '.join(' '.join(parser.parts).split())
    if len(content)<100: raise ValueError('Insufficient content')
    digest=hashlib.sha256(content.encode()).hexdigest(); item['baseline']=item['baseline'] or digest; item['pending']=item['pending'] or digest!=item['baseline']; item['hash']=digest; item['status']='changed' if item['pending'] else ('baseline' if not prior.get('baseline') else 'unchanged')
  except Exception as exc: item['status']='error'; item['error']=str(exc)[:200]
  results.append(item)
 path.write_text(json.dumps({'schema':1,'checkedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'sources':results},ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__': main()
