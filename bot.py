#!/usr/bin/env python3
"""Independent Persian trial subscription bot for PasarGuard."""
import os, sys, json, sqlite3, time, re, secrets, ipaddress, logging
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone, timedelta
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.error import HTTPError, URLError

VERSION = "1.0.0"
ROOT = os.environ.get("RAMAN_DATA", "/var/lib/ramantest")
CONFIG = os.environ.get("RAMAN_CONFIG", "/etc/ramantest/config.json")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("ramantest")
class Fault(Exception):
    def __init__(self, status=0):
        self.status = status
        super().__init__("HTTP " + str(status) if status else "connection failure")
class Invalid(Exception): pass
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs): return None
opener = build_opener(NoRedirect())
def http(url, method="GET", data=None, form=False, headers=None, timeout=15):
    h = {"Accept":"application/json", **(headers or {})}
    body = None
    if data is not None:
        h["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
        body = (urlencode(data) if form else json.dumps(data)).encode()
    try:
        with opener.open(Request(url, data=body, headers=h, method=method), timeout=timeout) as r:
            raw = r.read(8 * 1024 * 1024)
            try: return json.loads(raw) if raw else {}
            except ValueError: raise Fault(502) from None
    except HTTPError as e: raise Fault(e.code) from None
    except (OSError, ValueError, URLError): raise Fault() from None

def ip_base(value):
    m = re.fullmatch(r"([0-9.]+):([0-9]{1,5})", value.strip())
    if not m: raise Invalid("فقط IP و پورت مانند 10.121.21.34:8000، بدون /dashboard")
    try: ip = ipaddress.IPv4Address(m[1])
    except ValueError: raise Invalid("آدرس IP معتبر نیست.")
    port = int(m[2])
    if not 1 <= port <= 65535: raise Invalid("پورت معتبر نیست.")
    return "http://%s:%s" % (ip, port)

def domain(value):
    s = value.strip().lower().rstrip(".")
    try: s = s.encode("idna").decode("ascii")
    except UnicodeError: raise Invalid("دامنه معتبر نیست.")
    if len(s)>253 or not re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?",s):
        raise Invalid("فقط دامنه بدون پورت و بدون https:// وارد کنید.")
    return s

def volume(value):
    try:
        n = Decimal(value)
        if not n.is_finite() or n <= 0 or n > 10000: raise ValueError()
        b = n * 1000000000
        if b != b.to_integral_value(): raise ValueError()
        return int(b)
    except (InvalidOperation, ValueError): raise Invalid("حجم معتبر وارد کنید؛ مثلاً 0.1 برای 100 مگابایت.")

def number(value, low=1, high=1000000):
    try: n=int(value)
    except ValueError: raise Invalid("عدد صحیح وارد کنید.")
    if not low<=n<=high: raise Invalid("عدد خارج از محدوده است.")
    return n

def size(b):
    return str(b//1000000)+" مگابایت" if b<1000000000 and b%1000000==0 else format(Decimal(b)/1000000000,"f")+" گیگابایت"

def sub_link(raw, host):
    if not isinstance(raw,str) or not raw: raise Invalid("پنل لینک اشتراک برنگرداند.")
    u=urlsplit(raw)
    if u.scheme and u.scheme not in ("http","https"): raise Invalid("فرمت لینک پنل نامعتبر است.")
    if not u.path or u.path=="/": raise Invalid("مسیر لینک پنل نامعتبر است.")
    return urlunsplit(("https",host,"/"+u.path.lstrip("/"),u.query,u.fragment))

class Panel:
    def __init__(self, row):
        self.s = dict(row); self.token=None
        self.base=self.s.get("api") or self.s["base"]
    def login(self, discover=False):
        candidates=[self.base]
        if discover: candidates=list(dict.fromkeys([self.s["base"],self.s["base"]+"/dashboard"]))
        for base in candidates:
            try:
                r=http(base+"/api/admin/token","POST",{"username":self.s["login"],"password":self.s["password"]},True)
                if not isinstance(r,dict) or not r.get("access_token"): raise Fault(502)
                self.token=r["access_token"]; self.base=base; return
            except Fault as e:
                if discover and e.status in (404,405,502): continue
                raise
        raise Fault(404)
    def call(self,path,method="GET",data=None):
        if not self.token: self.login()
        try: return http(self.base+path,method,data,headers={"Authorization":"Bearer "+self.token})
        except Fault as e:
            if e.status!=401: raise
            self.login()
            return http(self.base+path,method,data,headers={"Authorization":"Bearer "+self.token})
    def groups(self):
        out=[]; offset=0
        while True:
            r=self.call("/api/groups?"+urlencode({"offset":offset,"limit":100}))
            items=r.get("groups",[]) if isinstance(r,dict) else r
            if not isinstance(items,list): raise Fault(502)
            out.extend(g for g in items if not g.get("is_disabled") and g.get("inbound_tags"))
            offset+=len(items)
            if not items or offset>= (r.get("total",offset) if isinstance(r,dict) else offset) or len(items)<100: break
            if offset>10000: raise Invalid("تعداد گروه‌ها بیش از محدوده است.")
        return out
    def lookup(self,name):
        for path in ("/api/user/by-username/","/api/user/"):
            try:
                r=self.call(path+name)
                if isinstance(r,dict) and r.get("username")==name: return r
            except Fault as e:
                if e.status not in (404,405): raise
        return None
    def provision(self, payload):
        name=payload["username"]
        r=self.lookup(name)
        if r is None:
            try: r=self.call("/api/user","POST",payload)
            except Fault as e:
                if e.status==409: r=self.lookup(name)
                else: raise
        if not isinstance(r,dict) or r.get("username")!=name: raise Fault(502)
        if not r.get("subscription_url"): r=self.lookup(name) or r
        if int(r.get("data_limit") or 0)!=payload["data_limit"]: raise Invalid("حجم برگشتی پنل با پلن یکسان نیست؛ مدیر بررسی کند.")
        exp=r.get("expire")
        try:
            actual=float(exp) if isinstance(exp,(int,float)) else datetime.fromisoformat(str(exp).replace("Z","+00:00")).timestamp()
            if abs(actual-payload["expire"])>60: raise ValueError()
        except (ValueError,TypeError,OverflowError): raise Invalid("انقضای برگشتی پنل معتبر نیست؛ مدیر بررسی کند.")
        return sub_link(r.get("subscription_url"),self.s["domain"])

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT, name TEXT, blocked INTEGER NOT NULL DEFAULT 0, allowance INTEGER, epoch INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS servers(id INTEGER PRIMARY KEY, base TEXT NOT NULL, api TEXT NOT NULL, domain TEXT NOT NULL, login TEXT NOT NULL, password TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY AUTOINCREMENT, server INTEGER NOT NULL REFERENCES servers(id), title TEXT NOT NULL, bytes INTEGER NOT NULL, days INTEGER NOT NULL, cap INTEGER NOT NULL, groups TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS claims(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL, plan INTEGER NOT NULL, epoch INTEGER NOT NULL, remark TEXT UNIQUE NOT NULL, payload TEXT NOT NULL, server INTEGER NOT NULL, title TEXT NOT NULL, status TEXT NOT NULL, link TEXT, created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS claims_count ON claims(uid,plan,epoch,status);
CREATE TABLE IF NOT EXISTS buttons(id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY,v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS outbox(id INTEGER PRIMARY KEY AUTOINCREMENT, uid INTEGER NOT NULL, body TEXT NOT NULL, next INTEGER NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0);
"""
def open_db(path):
    d=sqlite3.connect(path)
    d.row_factory=sqlite3.Row
    d.execute("PRAGMA journal_mode=WAL")
    d.execute("PRAGMA foreign_keys=ON")
    d.executescript(SCHEMA)
    return d

def reserve(d, uid, pid):
    with d:
        d.execute("BEGIN IMMEDIATE")
        user=d.execute("SELECT * FROM users WHERE id=?",(uid,)).fetchone()
        p=d.execute("SELECT * FROM plans WHERE id=? AND active=1",(pid,)).fetchone()
        if not user or user["blocked"]: raise Invalid("دسترسی شما محدود شده است.")
        if not p: raise Invalid("این پلن دیگر فعال نیست.")
        pending=d.execute("SELECT * FROM claims WHERE uid=? AND plan=? AND status='pending' ORDER BY id LIMIT 1",(uid,pid)).fetchone()
        if pending: return pending
        used=d.execute("SELECT count(*) FROM claims WHERE uid=? AND plan=? AND epoch=? AND status='done'",(uid,pid,user["epoch"])).fetchone()[0]
        cap=p["cap"] if user["allowance"] is None else user["allowance"]
        if cap!=-1 and used>=cap:
            last=d.execute("SELECT * FROM claims WHERE uid=? AND plan=? AND epoch=? AND status='done' ORDER BY id DESC LIMIT 1",(uid,pid,user["epoch"])).fetchone()
            return last if last else None
        name="test_"+str(uid)+"_"+secrets.token_hex(5)
        payload={"username":name,"status":"active","expire":int(time.time())+p["days"]*86400,"data_limit":p["bytes"],"data_limit_reset_strategy":"no_reset","group_ids":json.loads(p["groups"]),"note":"Telegram trial "+str(uid)}
        cur=d.execute("INSERT INTO claims(uid,plan,epoch,remark,payload,server,title,status,created) VALUES(?,?,?,?,?,?,?,'pending',?)",(uid,pid,user["epoch"],name,json.dumps(payload),p["server"],p["title"],int(time.time())))
        return d.execute("SELECT * FROM claims WHERE id=?",(cur.lastrowid,)).fetchone()

def kb(rows):
    return {"inline_keyboard":[[{"text":t,"callback_data":v} for t,v in row] for row in rows]}
def one(items): return [[x] for x in items]
BACK=[("🔙 بازگشت","a:home")]
class Bot:
    def __init__(self,cfg,db):
        self.cfg=cfg; self.db=db; self.admin=int(cfg["admin_id"]); self.wizard=None
        self.url="https://api.telegram.org/bot"+cfg["token"]+"/"
    def tg(self,method,**kw):
        r=http(self.url+method,"POST",kw,timeout=45 if method=="getUpdates" else 15)
        if not isinstance(r,dict) or not r.get("ok"): raise Fault(502)
        return r["result"]
    def send(self,uid,body,rows=None):
        kw={"chat_id":uid,"text":str(body)[:4096],"link_preview_options":{"is_disabled":True}}
        if rows is not None: kw["reply_markup"]=kb(rows)
        return self.tg("sendMessage",**kw)
    def q(self,sql,args=()): return self.db.execute(sql,args).fetchall()
    def row(self,sql,args=()): return self.db.execute(sql,args).fetchone()
    def write(self,sql,args=()):
        with self.db: return self.db.execute(sql,args)
    def queue(self,uid,body):
        self.write("INSERT INTO outbox(uid,body) VALUES(?,?)",(uid,body))
    def drain(self):
        now=int(time.time())
        for r in self.q("SELECT * FROM outbox WHERE next<=? ORDER BY id LIMIT 12",(now,)):
            try: self.send(r["uid"],r["body"])
            except Fault as e:
                if e.status in (400,403) or r["attempts"]>=8: self.write("DELETE FROM outbox WHERE id=?",(r["id"],))
                else: self.write("UPDATE outbox SET attempts=attempts+1,next=? WHERE id=?",(now+min(300,5*2**r["attempts"]),r["id"]))
                if e.status==429: break
            else: self.write("DELETE FROM outbox WHERE id=?",(r["id"],))
    def register(self,u):
        uid=u["id"]; un=u.get("username",""); name=u.get("first_name","")+" "+u.get("last_name","")
        with self.db:
            cur=self.db.execute("INSERT OR IGNORE INTO users(id,username,name) VALUES(?,?,?)",(uid,un,name.strip()))
            if cur.rowcount and uid!=self.admin:
                self.db.execute("INSERT INTO outbox(uid,body) VALUES(?,?)",(self.admin,"👤 کاربر جدید وارد ربات شد\nآیدی عددی: "+str(uid)+"\nنام کاربری: "+("@"+un if un else "ندارد")))
            self.db.execute("UPDATE users SET username=?,name=? WHERE id=?",(un,name.strip(),uid))
    def home(self,uid,page=0):
        page=max(0,page)
        custom=self.q("SELECT * FROM buttons ORDER BY id LIMIT 20 OFFSET ?",(page*20,))
        total=self.row("SELECT count(*) n FROM buttons")["n"]
        rows=one([("🎁 اشتراک تست","trial")]+[(r["title"],"b:"+str(r["id"])) for r in custom])
        nav=[]
        if page: nav.append(("قبلی","h:"+str(page-1)))
        if (page+1)*20<total: nav.append(("بعدی","h:"+str(page+1)))
        if nav: rows.append(nav)
        if uid==self.admin: rows+=one([("⚙️ مدیریت","a:home")])
        self.send(uid,"به ربات خوش آمدید 🌱\nگزینه مورد نظر را انتخاب کنید.",rows)
    def admin_home(self):
        self.wizard=None
        self.send(self.admin,"⚙️ پنل مدیریت",one([("🖥 تنظیمات سرور","a:servers"),("🔘 مدیریت دکمه‌ها","a:buttons"),("👥 کاربران","a:users:0"),("📢 پیام همگانی","a:broadcast"),("🔙 منوی اصلی","home")]))
    def servers(self):
        self.wizard=None
        self.send(self.admin,"تنظیمات سرور",one([("➕ افزودن سرور","a:addserver"),("➕ افزودن پلن","a:addplan"),("📋 پلن‌های اضافه‌شده","a:plans"),("🔄 ریست تمامی کاربران","a:resetall"),("🖥 سرورهای ثبت‌شده","a:serverlist"),BACK[0]]))
    def plans(self):
        rows=one([(r["title"],"a:plan:"+str(r["id"])) for r in self.q("SELECT * FROM plans WHERE active=1 ORDER BY id")])
        self.send(self.admin,"پلن‌های فعال",rows+one([("🔙 بازگشت","a:servers")]))
    def plan(self,pid):
        p=self.row("SELECT * FROM plans WHERE id=? AND active=1",(pid,))
        if not p: raise Invalid("پلن پیدا نشد.")
        self.send(self.admin,p["title"]+"\nحجم: "+size(p["bytes"])+"\nمدت: "+str(p["days"])+" روز\nسقف هر کاربر: "+str(p["cap"]),one([("✏️ نام","a:edit:"+str(pid)+":title"),("✏️ حجم","a:edit:"+str(pid)+":bytes"),("✏️ مدت","a:edit:"+str(pid)+":days"),("✏️ محدودیت","a:edit:"+str(pid)+":cap"),("🗑 حذف","a:delplan:"+str(pid)),("🔙 بازگشت","a:plans")]))
    def buttons(self,page=0):
        page=max(0,page)
        custom=self.q("SELECT * FROM buttons ORDER BY id LIMIT 20 OFFSET ?",(page*20,))
        total=self.row("SELECT count(*) n FROM buttons")["n"]
        rows=one([("➕ افزودن دکمه","a:addbutton")]+[("🗑 "+r["title"],"a:delbutton:"+str(r["id"])) for r in custom])
        nav=[]
        if page: nav.append(("قبلی","a:buttons:"+str(page-1)))
        if (page+1)*20<total: nav.append(("بعدی","a:buttons:"+str(page+1)))
        if nav: rows.append(nav)
        self.send(self.admin,"مدیریت دکمه‌ها؛ دکمه‌های سفارشی متن دلخواه نمایش می‌دهند.",rows+one(BACK))
    def users(self,page):
        page=max(0,page)
        rows=self.q("SELECT * FROM users ORDER BY id LIMIT 12 OFFSET ?",(page*12,))
        total=self.row("SELECT count(*) n FROM users")["n"]
        buttons=one([("🔎 سرچ کاربر","a:search")]+[(("🚫 " if r["blocked"] else "")+str(r["id"])+" "+(r["username"] or r["name"] or "")[:30],"a:user:"+str(r["id"])) for r in rows])
        nav=[]
        if page: nav.append(("قبلی","a:users:"+str(page-1)))
        if (page+1)*12<total: nav.append(("بعدی","a:users:"+str(page+1)))
        if nav: buttons.append(nav)
        self.send(self.admin,"تعداد کاربران: "+str(total),buttons+one(BACK))
    def user(self,uid):
        r=self.row("SELECT * FROM users WHERE id=?",(uid,))
        if not r: raise Invalid("کاربر پیدا نشد.")
        used=self.row("SELECT count(*) n FROM claims WHERE uid=? AND status='done' AND epoch=?",(uid,r["epoch"]))["n"]
        cap=r["allowance"]; cap="طبق پلن" if cap is None else ("نامحدود" if cap==-1 else str(cap))
        text="آیدی: "+str(uid)+"\nنام: "+r["name"]+"\nنام کاربری: "+(r["username"] or "ندارد")+"\nوضعیت: "+("مسدود" if r["blocked"] else "فعال")+"\nتست‌های دوره فعلی: "+str(used)+"\nسقف اختصاصی هر پلن: "+cap
        s=str(uid)
        self.send(self.admin,text,one([("رفع بلاک" if r["blocked"] else "بلاک","a:block:"+s),("💬 پیام خصوصی","a:pm:"+s),("🔄 ریست تست","a:resetuser:"+s),("➕ محدودیت اختصاصی","a:allow:"+s),("🔙 کاربران","a:users:0")]))
    def ask(self,step,prompt,**data):
        self.wizard={"step":step,**data}
        self.send(self.admin,prompt,one([("❌ لغو","a:home")]))
    def trial(self,uid):
        rows=self.q("SELECT * FROM plans WHERE active=1 ORDER BY id")
        if not rows: return self.send(uid,"در حال حاضر اشتراک تست فعال نیست.")
        self.send(uid,"پلن تست رایگان را انتخاب کنید.",one([(r["title"]+" | "+size(r["bytes"])+" | "+str(r["days"])+" روز","claim:"+str(r["id"])) for r in rows]+[("🔙 بازگشت","home")]))
    def claim(self,uid,pid):
        c=reserve(self.db,uid,pid)
        if c is None: return self.send(uid,"سهمیه شما تمام شده است.")
        if c["status"]=="done":
            return self.send(uid,"سهمیه این پلن تمام شده است. آخرین لینک ثبت‌شده:\n"+c["link"])
        p=json.loads(c["payload"]); s=self.row("SELECT * FROM servers WHERE id=?",(c["server"],))
        try: link=Panel(s).provision(p)
        except (Fault,Invalid) as e:
            # Definitive validation/auth failures do not consume quota; ambiguous requests retain the same remark.
            if isinstance(e,Fault) and e.status in (400,401,403,422):
                self.write("UPDATE claims SET status='failed' WHERE id=?",(c["id"],))
            self.queue(self.admin,"⚠️ خطای صدور تست\nآیدی: "+str(uid)+"\nریمارک: "+c["remark"]+"\nخطا: "+str(e))
            return self.send(uid,"صدور تست کامل نشد. لطفاً بعداً دوباره همین پلن را انتخاب کنید.")
        with self.db:
            self.db.execute("UPDATE claims SET status='done',link=? WHERE id=?",(link,c["id"]))
            self.db.execute("INSERT INTO outbox(uid,body) VALUES(?,?)",(self.admin,"🎁 اشتراک تست صادر شد\nآیدی عددی: "+str(uid)+"\nنام کاربری: "+(self.row("SELECT username FROM users WHERE id=?",(uid,))["username"] or "ندارد")+"\nریمارک: "+c["remark"]+"\nپلن: "+c["title"]+"\nحجم: "+size(p["data_limit"])))
        self.send(uid,"✅ اشتراک تست شما آماده است\nنام: "+c["remark"]+"\nحجم: "+size(p["data_limit"])+"\nانقضا (UTC): "+datetime.fromtimestamp(p["expire"],timezone.utc).strftime("%Y-%m-%d %H:%M")+"\nلینک اشتراک:\n"+link)
    def callback(self,uid,data):
        if data=="home": self.wizard=None if uid==self.admin else self.wizard; return self.home(uid)
        if data.startswith("h:"): return self.home(uid,int(data.split(":")[1]))
        if data=="trial": return self.trial(uid)
        if data.startswith("claim:"): return self.claim(uid,int(data.split(":")[1]))
        if data.startswith("b:"):
            b=self.row("SELECT * FROM buttons WHERE id=?",(int(data.split(":")[1]),))
            if b: return self.send(uid,b["body"])
            return self.home(uid)
        if not data.startswith("a:") or uid!=self.admin: return
        self.wizard=None
        a=data.split(":"); action=a[1]
        if action=="home": return self.admin_home()
        if action=="servers": return self.servers()
        if action=="plans": return self.plans()
        if action=="buttons": return self.buttons(int(a[2]) if len(a)>2 else 0)
        if action=="users": return self.users(int(a[2]))
        if action=="user": return self.user(int(a[2]))
        if action=="plan": return self.plan(int(a[2]))
        if action=="serverlist":
            return self.send(uid,"\n".join(str(r["id"])+" | "+r["base"]+"/dashboard | "+r["domain"] for r in self.q("SELECT * FROM servers")) or "سروری ثبت نشده.",one([("🔙 بازگشت","a:servers")]))
        if action=="addserver": return self.ask("ip","IP و پورت سرور را وارد کنید؛ مثل 10.121.21.34:8000\n/dashboard را وارد نکنید. اتصال HTTP رمزنگاری ندارد؛ فقط شبکه مورد اعتماد.")
        if action=="addplan":
            rows=self.q("SELECT * FROM servers ORDER BY id")
            if not rows: raise Invalid("ابتدا سرور اضافه کنید.")
            return self.send(uid,"سرور پلن را انتخاب کنید.",one([(r["base"],"a:choose:"+str(r["id"])) for r in rows]+[("🔙 بازگشت","a:servers")]))
        if action=="choose":
            sid=int(a[2]); r=self.row("SELECT * FROM servers WHERE id=?",(sid,))
            if not r: raise Invalid("سرور یافت نشد.")
            groups=Panel(r).groups()
            if not groups: raise Invalid("هیچ گروه فعال دارای inbound در پنل یافت نشد.")
            return self.ask("groups","آیدی گروه‌های مورد نظر (با کاما جدا کنید):\n"+"\n".join(str(g["id"])+" : "+g["name"] for g in groups)[:3500],sid=sid,allowed=[g["id"] for g in groups])
        if action=="edit":
            prompts={"title":"نام جدید پلن؟","bytes":"حجم جدید به گیگ؛ 0.1 = 100 مگابایت","days":"مدت جدید به روز؟","cap":"محدودیت جدید هر کاربر؟"}
            return self.ask("edit",prompts[a[3]],pid=int(a[2]),field=a[3])
        if action=="delplan": return self.send(uid,"پلن حذف شود؟ اشتراک‌های صادرشده دست‌نخورده می‌مانند.",one([("✅ تأیید","a:confirmdel:"+a[2]),("❌ لغو","a:plans")]))
        if action=="confirmdel":
            self.write("UPDATE plans SET active=0 WHERE id=?",(int(a[2]),)); return self.plans()
        if action=="resetall": return self.send(uid,"با تأیید، تمامی کسانی که اشتراک تست گرفته‌اند مجدداً می‌توانند تست دریافت کنند. اشتراک‌های قبلی حذف نمی‌شوند.",one([("✅ تأیید ریست","a:confirmreset"),("❌ لغو","a:servers")]))
        if action=="confirmreset":
            self.write("UPDATE users SET epoch=epoch+1"); self.send(uid,"✅ سهمیه تمام کاربران ریست شد."); return self.servers()
        if action=="addbutton": return self.ask("button_title","نام دکمه جدید را وارد کنید.")
        if action=="delbutton":
            self.write("DELETE FROM buttons WHERE id=?",(int(a[2]),)); return self.buttons()
        if action=="search": return self.ask("search","آیدی عددی کاربر را وارد کنید.")
        if action=="block":
            target=int(a[2])
            if target==self.admin: raise Invalid("مدیر قابل مسدودکردن نیست.")
            self.write("UPDATE users SET blocked=1-blocked WHERE id=?",(target,)); return self.user(target)
        if action=="resetuser":
            self.write("UPDATE users SET epoch=epoch+1 WHERE id=?",(int(a[2]),)); return self.user(int(a[2]))
        if action=="pm": return self.ask("pm","متن پیام خصوصی را وارد کنید.",target=int(a[2]))
        if action=="allow": return self.ask("allow","سقف اختصاصی هر پلن را وارد کنید؛ -1 نامحدود، 0 بازگشت به سقف پلن.",target=int(a[2]))
        if action=="broadcast": return self.ask("broadcast","متن پیام همگانی را وارد کنید.")
        if action=="confirmbroadcast": raise Invalid("برای تأیید، متن «ارسال» را در مرحله پیش‌نمایش بفرستید.")
    def message(self,uid,m):
        text=m.get("text","").strip()
        if text in ("/start","/cancel"):
            if uid==self.admin: self.wizard=None
            return self.home(uid)
        if uid!=self.admin or not self.wizard: return self.home(uid)
        if not text: raise Invalid("لطفاً متن وارد کنید.")
        w=self.wizard; step=w["step"]
        if step=="ip": return self.ask("domain","دامنه لینک ساب را بدون پورت و بدون https:// وارد کنید.",base=ip_base(text))
        if step=="domain": return self.ask("login","نام کاربری پنل را وارد کنید.",base=w["base"],domain=domain(text))
        if step=="login": return self.ask("password","رمز عبور پنل را وارد کنید. تلاش می‌شود پیام رمز حذف شود.",base=w["base"],domain=w["domain"],login=text)
        if step=="password":
            try: self.tg("deleteMessage",chat_id=uid,message_id=m["message_id"])
            except Fault: pass
            s={k:w[k] for k in ("base","domain","login")}; s["password"]=text
            panel=Panel(s); panel.login(discover=True)
            self.write("INSERT INTO servers(base,api,domain,login,password) VALUES(?,?,?,?,?)",(s["base"],panel.base,s["domain"],s["login"],s["password"]))
            self.wizard=None; self.send(uid,"✅ سرور ثبت شد و ورود API تأیید شد."); return self.servers()
        if step=="groups":
            try: ids=list(dict.fromkeys(int(x.strip()) for x in text.replace("،",",").split(",")))
            except ValueError: raise Invalid("آیدی گروه‌ها را با کاما جدا کنید.")
            if not ids or any(i not in w["allowed"] for i in ids): raise Invalid("گروه معتبر انتخاب کنید.")
            return self.ask("title","نام پلن تست را وارد کنید.",sid=w["sid"],groups=ids)
        if step=="title":
            if len(text)>45: raise Invalid("نام حداکثر ۴۵ حرف.")
            return self.ask("bytes","حجم به گیگابایت؛ 0.1 = 100 مگابایت، 0.2 = 200 مگابایت.",sid=w["sid"],groups=w["groups"],title=text)
        if step=="bytes": return self.ask("days","چند روز اعتبار داشته باشد؟",sid=w["sid"],groups=w["groups"],title=w["title"],bytes=volume(text))
        if step=="days": return self.ask("cap","هر کاربر چند بار بتواند این پلن را دریافت کند؟",sid=w["sid"],groups=w["groups"],title=w["title"],bytes=w["bytes"],days=number(text,1,3650))
        if step=="cap":
            self.write("INSERT INTO plans(server,title,bytes,days,cap,groups) VALUES(?,?,?,?,?,?)",(w["sid"],w["title"],w["bytes"],w["days"],number(text),json.dumps(w["groups"])))
            self.wizard=None; self.send(uid,"✅ پلن ثبت شد."); return self.plans()
        if step=="edit":
            f=w["field"]
            if f=="title":
                if len(text)>45: raise Invalid("نام حداکثر ۴۵ حرف.")
                value=text
            elif f=="bytes": value=volume(text)
            elif f=="days": value=number(text,1,3650)
            elif f=="cap": value=number(text)
            else: raise Invalid("فیلد نامعتبر.")
            self.write("UPDATE plans SET "+f+"=? WHERE id=? AND active=1",(value,w["pid"]))
            self.wizard=None; return self.plan(w["pid"])
        if step=="button_title":
            if len(text)>60: raise Invalid("نام حداکثر ۶۰ حرف.")
            return self.ask("button_body","متنی که با لمس دکمه نمایش داده شود را وارد کنید.",title=text)
        if step=="button_body":
            self.write("INSERT INTO buttons(title,body) VALUES(?,?)",(w["title"],text)); self.wizard=None; return self.buttons()
        if step=="search": self.wizard=None; return self.user(number(text,1,2**63-1))
        if step=="allow":
            value=number(text,-1,1000000)
            self.write("UPDATE users SET allowance=? WHERE id=?",(value or None,w["target"])); self.wizard=None; return self.user(w["target"])
        if step=="pm":
            self.send(w["target"],text); self.wizard=None; self.send(uid,"✅ پیام ارسال شد."); return self.user(w["target"])
        if step=="broadcast": return self.ask("broadcast_confirm","پیش‌نمایش:\n"+text+"\n\nبرای تأیید کلمه ارسال را بفرستید یا لغو کنید.",body=text)
        if step=="broadcast_confirm":
            if text!="ارسال": raise Invalid("برای تأیید دقیقاً «ارسال» را وارد کنید.")
            with self.db:
                cur=self.db.execute("INSERT INTO outbox(uid,body) SELECT id,? FROM users WHERE blocked=0 AND id<>?",(w["body"],self.admin))
            self.wizard=None; self.send(uid,"✅ "+str(cur.rowcount)+" پیام در صف ارسال قرار گرفت."); return self.admin_home()
    def handle(self,update):
        cb=update.get("callback_query"); m=(cb or {}).get("message") if cb else update.get("message")
        if not m or m.get("chat",{}).get("type")!="private": return
        u=cb["from"] if cb else m["from"]; uid=u["id"]
        if uid!=m["chat"]["id"]: return
        if cb:
            try: self.tg("answerCallbackQuery",callback_query_id=cb["id"])
            except Fault: pass
        self.register(u)
        if self.row("SELECT blocked FROM users WHERE id=?",(uid,))["blocked"] and uid!=self.admin:
            return self.send(uid,"دسترسی شما مسدود شده است.")
        try:
            if cb: self.callback(uid,cb.get("data",""))
            else: self.message(uid,m)
        except Invalid as e: self.send(uid,str(e))
        except Fault as e: self.send(uid,"خطای ارتباط: "+str(e)+"؛ دوباره تلاش کنید.")
    def run(self):
        self.tg("deleteWebhook",drop_pending_updates=False)
        log.info("Bot started version %s",VERSION)
        r=self.row("SELECT v FROM kv WHERE k='offset'"); offset=int(r["v"]) if r else 0
        while True:
            try:
                self.drain()
                queued=self.row("SELECT 1 FROM outbox WHERE next<=? LIMIT 1",(int(time.time()),))
                updates=self.tg("getUpdates",offset=offset,timeout=1 if queued else 20,allowed_updates=["message","callback_query"])
                for u in updates:
                    try: self.handle(u)
                    except Exception as e: log.warning("Update failed: %s",type(e).__name__)
                    offset=u["update_id"]+1
                    self.write("INSERT OR REPLACE INTO kv(k,v) VALUES('offset',?)",(str(offset),))
            except Exception as e:
                log.warning("Polling interrupted: %s",type(e).__name__); time.sleep(3)

def main():
    os.umask(0o077)
    with open(CONFIG) as f: cfg=json.load(f)
    if not re.fullmatch(r"\d+:[A-Za-z0-9_-]+",cfg["token"]) or int(cfg["admin_id"])<=0: raise SystemExit("Invalid config")
    os.makedirs(ROOT,mode=0o700,exist_ok=True)
    b=Bot(cfg,open_db(os.path.join(ROOT,"bot.sqlite3")))
    b.run()

if __name__=="__main__": main()
