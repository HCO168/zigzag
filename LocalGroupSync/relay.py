"""Opt-in, authenticated local-only tab-group exchange. No remote dependencies."""
import copy, hmac, json, os, re, secrets, sys, tempfile, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import unquote, urlsplit

ROOT = Path(os.environ.get('LOCAL_GROUP_HOME',Path.home()/'Library/Application Support/LocalGroupSync'))
PORT=18649
LIMIT=2**20
LOCK=Lock()
PEERS=('chrome','zigzag')
SENSITIVE=re.compile(r'(?:[/?&#;=]|^)(?:[^/?&#=]*?(?:token|secret|password|signature|credential|api[_-]?key|ticket|sessionid|jwt)|code|key|sid|session|auth|oauth2?|login|signin|logout|signout|callback|reset|verify|sso|saml)(?:[/?&#;=]|$)',re.I)

def safe(url):
    if not isinstance(url,str) or len(url.encode())>4096 or '\\' in url or any(ord(c)<33 for c in url):return False
    try:
        p=urlsplit(url); host=p.hostname or ''
        if p.scheme!='https' or p.port not in (None,443) or '@' in p.netloc or not re.fullmatch(r'[a-z0-9.-]+\.[a-z]{2,}',host):return False
        if host.endswith(('.localhost','.local')) or SENSITIVE.search(unquote(url)):return False
        return True
    except ValueError:return False

def save(path,obj):
    with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as f:
        json.dump(obj,f,ensure_ascii=False)
        f.flush();os.fsync(f.fileno())
    os.replace(f.name,path)

def valid(x):
    return (isinstance(x,dict) and set(x)=={'id','name','collapsed','urls'} and
            isinstance(x['id'],str) and 0<len(x['id'])<=90 and
            isinstance(x['name'],str) and 0<len(x['name'].strip())<=200 and
            isinstance(x['collapsed'],bool) and isinstance(x['urls'],list) and
            1<=len(x['urls'])<=100 and all(safe(u) for u in x['urls']))

def reconcile(state,side,request,names):
    # Entries stay in the ledger if one window closes. Absence never closes tabs.
    groups=request['groups'];blocked=request['blocked']
    if not isinstance(groups,list) or not all(valid(g) for g in groups) or len(groups)>100:raise ValueError()
    if not isinstance(blocked,list) or not all(isinstance(n,str) for n in blocked):raise ValueError()
    # Advance a peer's base only after it confirms applying a specific reply.
    # A user may have made another edit before the next periodic snapshot.
    for ack in request.get('applied',[]):
        if not valid(ack):raise ValueError()
        value={k:v for k,v in ack.items() if k!='id'}
        for x in state:
            if x.get('sent',{}).get(side)==value and not any(g['id']==x['ids'].get(side) and g['id']!=ack['id'] for g in groups):
                x['seen'][side]=value
                x['ids'][side]=ack['id']
                x['sent'].pop(side,None)
                break
    def send(x,local):
        x.setdefault('sent',{})[side]=copy.deepcopy(x['data'])
        x['sent'][side]['collapsed']=local['collapsed']
        changes.append(dict(x['sent'][side],id=local['id']))
    changes=[];catalog=[];conflicts=0
    readonly=request.get('readonly',[])
    if not isinstance(readonly,list) or not all(isinstance(i,str) for i in readonly):raise ValueError()
    claimed=set()
    for g in groups:
        data={k:v for k,v in g.items() if k!='id'}
        if g['name'] in blocked or sum(h['name']==g['name'] for h in groups)>1:
            conflicts+=1;continue
        match=next((x for x in state if x['ids'].get(side)==g['id']),None)
        if not match:
            candidates=[x for x in state if x['data']['name']==g['name']]
            if len(candidates)>1:conflicts+=1;continue
            if not candidates:
                if g['name'] not in names and '*' not in names: continue
                match={'ids':{},'seen':{},'data':data}
                state.append(match)
            else:match=candidates[0]
        if id(match) in claimed:raise ValueError()
        claimed.add(id(match))
        old=match['seen'].get(side)
        current=match['data']
        if old is None and data['urls']!=current['urls']:
            # A pre-existing namesake with different content needs manual resolution.
            conflicts+=1;continue
        match['ids'][side]=g['id']
        if side=='chrome':
            match['readonly']=g['id'] in readonly
        elif match.get('readonly') and old is not None and any(
                data[k]!=old[k] and data[k]!=current[k] for k in ('name','urls')):
            conflicts+=1;continue
        # Folding is local. Focusing a newly opened group must not expand its peer.
        if old is not None:
            merged=current.copy()
            data['collapsed']=current['collapsed']
            for field in ('name','urls'):
                if data[field]==old[field] or data[field]==current[field]:continue
                if current[field]!=old[field]:break
                merged[field]=data[field]
            else:
                match['data']=merged
                match['seen'][side]=data
                if merged!=data:send(match,g)
                continue
            conflicts+=1;continue
        match['seen'][side]=data
        if data['name']!=current['name']:send(match,g)
    for x in state:
        if id(x) in claimed or x['data']['name'] in blocked:continue
        if any(g['name']==x['data']['name'] for g in groups):continue
        if sum(y['data']['name']==x['data']['name'] for y in state)!=1:continue
        x.setdefault('sent',{})[side]=copy.deepcopy(x['data'])
        catalog.append(dict(x['data'],id=''))
    return {'changes':changes,'conflicts':conflicts,'catalog':catalog}

class Handler(BaseHTTPRequestHandler):
    timeout=4
    def log_message(self,*args):pass
    def reply(self,status,obj=None):
        buf=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type','application/json')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(buf)))
        self.end_headers();self.wfile.write(buf)
    def do_POST(self):
        side=self.path[1:]
        if side not in PEERS or self.headers.get('Host')!=f'127.0.0.1:{PORT}':return self.reply(403)
        auth=self.headers.get('Authorization','').encode()
        if not hmac.compare_digest(auth,('Bearer '+config[side]).encode()):return self.reply(403)
        try:
            n=int(self.headers.get('Content-Length','0'))
            if not 0<n<=LIMIT:return self.reply(413)
            req=json.loads(self.rfile.read(n))
            with LOCK:
                file=ROOT/'groups.json'
                s=json.loads(file.read_text()) if file.exists() else []
                prev=copy.deepcopy(s)
                reply=reconcile(s,side,req,config['names'])
                if prev!=s:
                    if prev:
                        save(ROOT/('backup-%d.json'%time.time_ns()),prev)
                        for f in sorted(ROOT.glob('backup-*.json'))[:-30]:f.unlink()
                    save(file,s)
                save(ROOT/(side+'.status'),dict(time=time.time(),count=len(req['groups']),blocked=len(req['blocked']),catalog=len(reply['catalog']),pending=len(reply['changes']),conflicts=reply['conflicts']))
            self.reply(200,reply)
        except (TypeError,ValueError,KeyError,RecursionError):self.reply(400)

if __name__=='__main__':
    os.umask(0o077)
    config=json.loads((ROOT/'config.json').read_text())
    ThreadingHTTPServer(('127.0.0.1',PORT),Handler).serve_forever()
