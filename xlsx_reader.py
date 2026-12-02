import zipfile,xml.etree.ElementTree as E,glob,collections,statistics as S
N='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
def sheet(path,i):
 with zipfile.ZipFile(path) as z:
  ss=[]
  if 'xl/sharedStrings.xml' in z.namelist():ss=[''.join(t.text or '' for t in x.iter(N+'t')) for x in E.fromstring(z.read('xl/sharedStrings.xml'))]
  with z.open(f'xl/worksheets/sheet{i}.xml') as f:
   hdr=None
   for ev,x in E.iterparse(f,events=('end',)):
    if x.tag!=N+'row':continue
    row={}
    for c in x:
     if c.tag!=N+'c':continue
     idx=0
     for ch in c.get('r',''):
      if not ch.isalpha():break
      idx=idx*26+ord(ch)-64
     v=c.find(N+'v');val=v.text if v is not None else ''.join(q.text or '' for q in c.iter(N+'t'))
     row[idx]=ss[int(val)] if c.get('t')=='s' and val else val
    rn=int(x.get('r'));x.clear()
    if rn==3:hdr=row
    elif rn>3 and hdr:yield {v:row.get(k,'') for k,v in hdr.items() if v}
