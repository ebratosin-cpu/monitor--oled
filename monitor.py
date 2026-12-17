import json,os,re,hashlib,smtplib,datetime as dt,requests
from bs4 import BeautifulSoup
from email.message import EmailMessage
R=os.path.dirname(os.path.abspath(__file__));D=f"{R}/docs/data"
C=json.load(open(f"{R}/config.json"))
H={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64) Chrome/124 Safari/537.36","Accept-Language":"ro-RO,ro;q=0.9"}
OLED=re.compile(r"\boled\b|qd-?oled",re.I)
now=dt.datetime.now(dt.timezone.utc);NOW=now.isoformat(timespec="minutes")
def jl(p,d):
    try:return json.load(open(p))
    except Exception:return d
def walk(n,o):
    if isinstance(n,list):[walk(x,o) for x in n]
    elif isinstance(n,dict):
        t=n.get("@type")
        if t=="Product" or (isinstance(t,list) and "Product" in t):o.append(n)
        for v in n.values():
            if isinstance(v,(dict,list)):walk(v,o)
def num(x):
    try:return float(str(x).replace(",","."))
    except Exception:return None
def parse(html,base):
    out=[];s=BeautifulSoup(html,"html.parser")
    for tag in s.find_all("script",type="application/ld+json"):
        try:walk(json.loads(tag.string or ""),out)
        except Exception:pass
    res=[]
    for p in out:
        o=p.get("offers") or {}
        o=o[0] if isinstance(o,list) and o else o
        if not isinstance(o,dict):continue
        pr=num(o.get("price") or o.get("lowPrice"));name=p.get("name","")
        if not pr or pr<=0 or not OLED.search(name) or re.search(r"\b(monitor|laptop|telefon|tableta|smartphone)\b",name,re.I) or o.get("priceCurrency","RON") not in ("RON","LEI"):continue
        img=p.get("image");img=img[0] if isinstance(img,list) and img else img
        av=str(o.get("availability",""))
        st="out" if "OutOfStock" in av or "SoldOut" in av else "limited" if "Limited" in av else "in" if "InStock" in av else "?"
        res.append(dict(name=name,price=pr,img=img if isinstance(img,str) else None,
          url=requests.compat.urljoin(base,o.get("url") or p.get("url") or base),stock=st))
    return res
def cm(name):
    name=name.lower()
    m=re.search(r"(\d{2,3})\s?(?:cm|\")",name) or None
    if m and 80<=int(m.group(1))<=260 and "cm" in m.group(0):return int(m.group(1))
    m=re.search(r"(\d{2,3})\s?(?:inch|inci|\"|”)",name,re.I)
    return round(int(m.group(1))*2.54) if m else None
def priority(name,d):
    return bool(d and (lo<=d<=hi or (d==107 and re.search(r'\b42\s*(?:inch|inci|"|”)',name,re.I))))
def send(msg):
    print("ALERTA:",msg)
    t,c=os.getenv("TG_TOKEN"),os.getenv("TG_CHAT")
    if t and c:requests.post(f"https://api.telegram.org/bot{t}/sendMessage",data={"chat_id":c,"text":msg,"disable_web_page_preview":"true"},timeout=20).raise_for_status()
    if os.getenv("SMTP_HOST") and os.getenv("MAIL_TO"):
        m=EmailMessage();m["Subject"]="Alerta TV OLED";m["From"]=os.getenv("SMTP_USER");m["To"]=os.getenv("MAIL_TO");m.set_content(msg)
        with smtplib.SMTP_SSL(os.getenv("SMTP_HOST"),465) as s:s.login(os.getenv("SMTP_USER"),os.getenv("SMTP_PASS"));s.send_message(m)
hist=jl(f"{D}/history.json",{});state=jl(f"{D}/state.json",{});old={i["key"]:i for i in jl(f"{D}/latest.json",{}).get("items",[])}
items=[];B=C["budget"];lo,hi=C["prio_cm"];a,b=C["prio_band"];status={}
for shop,url in C["shops"].items():
    try:
        r=requests.get(url,headers=H,timeout=30);r.raise_for_status();f=parse(r.text,url);status[shop]=f"{len(f)} produse"
    except Exception as e:
        status[shop]="eroare: "+str(e)[:80];continue
    for p in f:
        if not p["url"].startswith(("https://","http://")) or p["url"]==url:continue
        k=hashlib.md5(p["url"].encode()).hexdigest()[:12];h=hist.setdefault(k,[])
        prev=h[-1][1] if h else None;ps=[x[1] for x in h]
        t30=[x[1] for x in h if (now-dt.datetime.fromisoformat(x[0])).days<=30]
        mn=min(ps) if ps else None;avg=round(sum(t30)/len(t30)) if t30 else None
        pst=old.get(k,{}).get("stock")
        d=cm(p["name"]);low=p["name"].lower()
        cond="resigilat" if "resigilat" in low else "expus" if "expus" in low else "nou"
        pr=p["price"];ev=[]
        if pr<=B and (prev is None or prev>B):ev.append("Sub/la "+str(B)+" lei"+(" (produs nou in lista)" if prev is None else ""))
        if prev:
            for t in (20,15,10,5):
                if (prev-pr)/prev*100>=t:ev.append(f"Scadere {t}%+ (de la {prev:.0f})");break
        if mn and len(ps)>=3 and pr<mn:ev.append("Minim istoric cunoscut")
        if pst=="out" and p["stock"] in ("in","limited") and pr<=B:ev.append("Revenit in stoc in buget")
        if not h or h[-1][1]!=pr or h[-1][0][:10]!=NOW[:10]:h.append([NOW,pr])
        h[:]=h[-9000:]
        rec,why="y","Istoric insuficient: mai urmareste"
        if len(ps)>=5 and mn:
            if pr<=mn*1.03 and pr<=B:rec,why="g","Aproape de minimul istoric si in buget"
            elif avg and pr>avg*1.05:rec,why="r","Peste media ultimelor 30 zile"
            elif avg and pr<=avg*.95:rec,why="g","Sub media ultimelor 30 zile"
            else:rec,why="y","Aproape de medie; asteapta o scadere"
        if pr>B and rec=="g":rec="y"
        prio=priority(p["name"],d)
        if p["stock"]=="out" or pr>B:state.pop(k,None)
        if p["stock"] in ("in","limited") and pr<=B:
            if k not in state and not ev:ev.append("Disponibil in buget")
            if prev and pr<prev and not ev:ev.append("Pret redus")
        if ev and pr<=B and p["stock"] in ("in","limited"):
            sig="|".join(ev)+str(pr)
            if state.get(k)!=sig:
                state[k]=sig;star="⭐ PRIORITAR " if prio else ""
                if prio and a<=pr<=b:star="🔥🔥 "+star
                send(f"{star}{shop}: {p['name']}\n{pr:.2f} lei ({cond}, {d or '?'} cm)\n"+"; ".join(ev)+f"\n{p['url']}")
        items.append(dict(key=k,name=p["name"],cm=d,year=None,shop=shop,cond=cond,prev=prev,price=pr,
          disc=round(prev-pr) if prev and prev!=pr else None,pct=round((prev-pr)/prev*100,1) if prev and prev!=pr else None,
          min=min(pr,mn or pr),avg30=avg,stock=p["stock"],buc=None,url=p["url"],img=p["img"],checked=NOW,rec=rec,why=why,prio=prio))
os.makedirs(D,exist_ok=True)
json.dump(dict(updated=NOW,status=status,items=items),open(f"{D}/latest.json","w"),ensure_ascii=False)
json.dump(hist,open(f"{D}/history.json","w"));json.dump(state,open(f"{D}/state.json","w"))
