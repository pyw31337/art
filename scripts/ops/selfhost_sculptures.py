"""조각 명작 이미지를 위키미디어에서 받아 assets/sculpt/<sha256앞12자>.webp 로 자체 보관한다(멱등·이어받기).
사용: python3 scripts/ops/selfhost_sculptures.py   (build_site_data.py 의 _own() 이 보관본을 자동으로 쓴다)
"""
import json,hashlib,io,time,os,sys,urllib.request
from PIL import Image, ImageOps
UA="LetsArtBot/1.0 (self-hosting open-licensed images; contact via github pyw31337/art)"
d=json.load(open('data/curated_sculptures.json'))['sculptures']
out='assets/sculpt'; m={}
def key(u): return hashlib.sha256(u.encode()).hexdigest()[:12]
def get(u):
    for i in range(6):
        try:
            r=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':UA}),timeout=60)
            return r.read()
        except Exception as e:
            time.sleep(10+i*10)
    return None
for a in d:
    for f,w,q in (('img',1280,76),('thumb',500,72)):
        u=a.get(f)
        if not u: continue
        k=key(u); p=f'{out}/{k}.webp'
        if os.path.exists(p): m[u]=p; continue
        b=get(u)
        if not b: print('FAIL',a['id'],f); continue
        im=ImageOps.exif_transpose(Image.open(io.BytesIO(b))).convert('RGB')
        im.thumbnail((w,w*2)); im.save(p,'WEBP',quality=q,method=6)
        m[u]=p; print('ok',a['id'],f,os.path.getsize(p)//1024,'KB',flush=True)
        time.sleep(2)
print(f'보관 {len(m)}개 / 실패 {sum(1 for a in d for f in ("img","thumb") if a.get(f) and a[f] not in m)}개')
