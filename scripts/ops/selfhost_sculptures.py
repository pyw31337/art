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
    for i in range(int(os.environ.get('RETRIES','6'))):
        try:
            r=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':UA}),timeout=60)
            return r.read()
        except Exception as e:
            time.sleep(10+i*10)
    return None
idx_p=f'{out}/index.json'
idx=json.load(open(idx_p)) if os.path.exists(idx_p) else {}
def save(im,path,q):
    im.save(path,'WEBP',quality=q,method=6); idx[os.path.basename(path)]={'w':im.width,'h':im.height}
for a in d:
    u=a.get('img'); t=a.get('thumb')
    if not u: continue
    p=f'{out}/{key(u)}.webp'
    if not os.path.exists(p):
        b=get(u)
        if not b: print('FAIL',a['id']); continue
        im=ImageOps.exif_transpose(Image.open(io.BytesIO(b))).convert('RGB')
        im.thumbnail((1280,2560)); save(im,p,76); print('ok',a['id'],os.path.getsize(p)//1024,'KB',flush=True)
        time.sleep(2)
    m[u]=p
    json.dump(idx,open(idx_p,'w'))  # 중간에 끊겨도 이어받을 수 있게 매번 기록
    # 목록·카드용 작은 사본은 받아 둔 1280px 에서 만든다(추가 요청 없음). 카드 기준(600px 이상)을 넘도록 800px.
    if t and t!=u:
        tp=f'{out}/{key(t)}.webp'
        im=Image.open(p).convert('RGB'); im.thumbnail((800,1600)); save(im,tp,72); m[t]=tp
    idx.setdefault(os.path.basename(p),{'w':Image.open(p).width,'h':Image.open(p).height})
json.dump(idx,open(idx_p,'w'))
print(f'보관 {len(m)}개 / 실패 {sum(1 for a in d for f in ("img","thumb") if a.get(f) and a[f] not in m)}개')
