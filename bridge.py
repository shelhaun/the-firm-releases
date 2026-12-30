"""The firm | standalone research bridge for Ubuntu. Python 3.12, stdlib."""
import base64, datetime as dt, hashlib, http.client, json, math, os, re
import secrets, shutil, subprocess, sys, time
from pathlib import Path
ROOT=Path('/var/lib/firm-bridge')
STATE=ROOT/'control'
INBOX=STATE/'inbox'
V1=Path('/var/lib/firm-os')
APP=Path('/opt/firm-bridge')
REPO='shelhaun/the-firm-releases'
FIRST='0d771f29864d69a65a1d2451fac66925095a09607c3d8b0d3453ce841e4d83cd'
SYMS=set('SPY QQQ IWM XLK XLF XLE SMH GLD TLT'.split())
def require(x,label):
    if not x: raise ValueError(label)
def raw(x):return json.dumps(x,allow_nan=False,sort_keys=True,separators=(',',':'))
def sha(text):return hashlib.sha256(text.encode()).hexdigest()
def load(p):
    require(p.stat().st_size<=8_000_000,'file size')
    return json.loads(p.read_bytes())
def save(p,x):
    tmp=p.with_suffix('.part')
    with tmp.open('w') as f:
        f.write(raw(x));f.flush();os.fsync(f.fileno())
    tmp.replace(p)
def check(x):
    require(set(x)=={'schema','source','sha256','version'} and x['schema']=='paper-plan-1','schema')
    require(type(x['version'])==int and 1<=x['version']<=999999,'serial')
    require(type(x['source'])==str and len(x['source'].encode())<=48000 and sha(x['source'])==x['sha256'],'hash')
    return x
def api(host,path,data=None):
    headers={'User-Agent':'DiscordBot (https://discord.com, 1.0)' if host=='discord.com' else 'Firm-Bridge'}
    if host=='discord.com':
        headers.update({'Authorization':'Bot '+os.environ['DISCORD_TOKEN'],'Content-Type':'application/json'})
    c=http.client.HTTPSConnection(host,timeout=12)
    try:
        c.request('POST' if data else 'GET',path,raw(data) if data else None,headers)
        r=c.getresponse();body=r.read(500001)
        if r.status==429:time.sleep(30)
        require(r.status==200 and len(body)<=500000,'HTTP '+str(r.status))
        return json.loads(body)
    finally:c.close()
def github(s):
    path='/repos/'+REPO
    repo=api('api.github.com',path)
    require(repo['full_name'].lower()==REPO and not repo['fork'] and not repo['archived'],'repository')
    identity=[repo['id'],repo['owner']['id']]
    require(identity==[1518424462,263348376],'wrong origin')
    if s.get('identity'):require(identity==s['identity'],'repository identity changed')
    ref=api('api.github.com',path+'/git/ref/heads/main')['object']
    require(ref['type']=='commit' and re.fullmatch('[0-9a-f]{40}',ref['sha']),'commit')
    changes=api('api.github.com',path+'/commits?path=bridge.json&per_page=1&sha='+ref['sha'])
    require(len(changes)==1 and (changes[0].get('author') or {}).get('id')==263348376,'release author')
    file=api('api.github.com',path+'/contents/bridge.json?ref='+ref['sha'])
    require(file['type']=='file' and file['path']=='bridge.json' and file['encoding']=='base64','release type')
    b=base64.b64decode(file['content'])
    require(len(b)==file['size']<=90000,'release size')
    x=check(json.loads(b))
    if not s.get('identity'):
        require(x['version']==1 and x['sha256']==FIRST,'unexpected first module')
        s['identity']=identity
    return x,ref['sha']
def export():
    # Runs only under the existing read-only snapshot identity.
    out=ROOT/'feed/prices'
    if (V1/'freeze').exists() or not (V1/'latest.json').exists():
        save(out,{'status':'waiting or V1 frozen'});return
    a=load(V1/'latest.json');days=a['dates'];data=a['series']
    require(a['digest']==sha(json.dumps([days,data],sort_keys=True)),'source digest')
    require(set(data)==SYMS and days[-1]==a['day'] and len(days)>=600,'coverage')
    dates=[dt.date.fromisoformat(k) for k in days[-600:]]
    require(all(0<(b-a).days<=5 for a,b in zip(dates,dates[1:])),'session gap')
    prices={}
    for k,v in data.items():
        require(len(v)==len(days),'bar count')
        prices[k]=[]
        for day,(n,o,h,l,c) in zip(dates,v[-600:]):
            require(day.toordinal()==n and all(math.isfinite(z) and z>0 for z in (o,h,l,c)) and l<=min(o,c)<=max(o,c)<=h,'bar')
            prices[k].append([o,c])
    save(out,dict(status='ready',dates=days[-600:],prices=prices))
def inputs():
    p=ROOT/'feed/prices'
    require(abs(time.time()-p.stat().st_mtime)<2100,'snapshot publisher stale')
    x=load(p)
    require(x['status']=='ready','waiting for V1 or frozen')
    require(0<=(dt.datetime.now(dt.timezone.utc).date()-dt.date.fromisoformat(x['dates'][-1])).days<=5,'snapshot age')
    return x
def validate(plan):
    require(type(plan)==dict and set(plan)<=SYMS and all(type(v) in (int,float) and math.isfinite(v) and 0<=v<=1 for v in plan.values()) and sum(plan.values())<=1.0000000001,'bad allocation')
    return plan
def decisions():
    job=load(Path('/incoming/job'))
    if job.get('idle'):return
    # Only this systemd-confined process evaluates submitted Python.
    require(os.getuid()!=0 and Path('/BRIDGE_SANDBOX').is_file(),'isolation')
    x=check(job['release']);prices=job['data']['prices'];ctx={}
    exec(compile(x['source'],'paper-module','exec'),ctx)
    def trial(i):
        h={k:tuple(c for o,c in v[i-200:i]) for k,v in prices.items()}
        return validate(ctx['plan'](h))
    plans=[trial(i) for i in range(200,601)]
    for i in (200,351,599,600):require(trial(i)==plans[i-200],'unstable')
    print(raw(dict(id=job['id'],plans=plans)),flush=True)
def simulate(data,plans,bps,start=200):
    # Next-open proportional reallocation, reduce buys to cover costs; close mark.
    fee=bps/10000;cash=peak=1000.;dd=0.;held={};p=data['prices']
    for i in range(start,600):
        w=plans[i-200]
        nav=cash+sum(q*p[k][i][0] for k,q in held.items())
        for k,q in list(held.items()):
            op=p[k][i][0];sold=max(0,q-nav*w.get(k,0)/op)
            cash+=sold*op*(1-fee);held[k]-=sold
        buys={k:max(0,nav*v-p[k][i][0]*held.get(k,0)) for k,v in w.items()}
        scale=min(1,max(0,cash)/max(sum(buys.values())*(1+fee),1e-10))
        for k,v in buys.items():
            held[k]=held.get(k,0)+scale*v/p[k][i][0];cash-=v*scale*(1+fee)
        equity=cash+sum(q*p[k][i][1] for k,q in held.items())
        require(cash>=-1e-6 and math.isfinite(equity) and equity>0,'ledger')
        peak=max(peak,equity);dd=max(dd,1-equity/peak)
    return [round(equity,4),round(dd*100,3)]
def assess(job,answer):
    require(answer['id']==job['id'],'wrong run')
    plans=answer['plans'];require(type(plans)==list and len(plans)==401,'incomplete')
    for w in plans:validate(w)
    return dict(day=job['data']['dates'][-1],base=simulate(job['data'],plans,3),stress=simulate(job['data'],plans,10),plan=plans[-1],trace=sha(raw(plans)))

def persist(s):save(STATE/'registry',s)
def event(s,text):
    s['history']=(s['history']+[time.strftime('%m-%d %H:%M UTC ',time.gmtime())+text])[-30:]
    s['notice']=True
def version(x):return x['version'] if x else 0
def initial():
    return dict(active=None,previous=None,high=0,history=[],frozen=False,pending=None,next=0,status='waiting')
def queue(s,x,data,commit,prior=None):
    j=dict(id=secrets.token_hex(16),release=check(x),data=data)
    s['pending']=dict(id=j['id'],prior=prior,commit=commit,until=time.time()+300,version=x['version'])
    s['status']='testing v%d pass %d'%(x['version'],2 if prior else 1)
    persist(s);save(INBOX/'job',j);(INBOX/'job').chmod(0o644)
def clear(s):
    s['pending']=None
    save(INBOX/'job',{'idle':True});(INBOX/'job').chmod(0o644)
def undo(s):
    s['active']=s['previous'];s['previous']=None;s['result']=None;s['frozen']=True
def fail(s,label):
    n=s['pending']['version']
    if version(s['active'])==n:undo(s)
    clear(s);s['status']='quarantined v%d '%n+label
    event(s,s['status']+' · active v'+str(version(s['active'])))
def tick(s):
    p=s['pending']
    if p:
        if time.time()>p['until']:return fail(s,'timeout')
        try:a=load(ROOT/'answer')
        except (ValueError,OSError):return
        if not isinstance(a,dict) or a.get('id')!=p['id']:return
        job=load(INBOX/'job');x=check(job['release'])
        require(job['id']==p['id'] and p['version']==x['version'],'job changed')
        try:r=assess(job,a)
        except Exception:return fail(s,'invalid output')
        if not p['prior']:return queue(s,x,job['data'],p['commit'],r)
        if r!=p['prior']:return fail(s,'inconsistent plans')
        if inputs()!=job['data']:
            clear(s);s['status']='input changed, retry';s['next']=0;s['retry']=x['version'];return
        if version(s['active'])!=x['version']:
            s['previous']=s['active'];s['active']=x
            event(s,'Activated v%d · '%x['version']+p['commit'][:12])
        else:event(s,'Rechecked v%d'%x['version'])
        s['result']=r;s['status']='verified';clear(s);return
    if s['frozen'] or time.time()<s['next']:return
    s['next']=time.time()+900
    x,c=github(s);n=x['version']
    s['feed']='main '+c[:12]+' · v'+str(n)
    data=inputs()
    require(n>=s['high'],'older release')
    if n==s['high']:require(s['hash']==x['sha256'],'version reused')
    if n>s['high'] or s.get('retry')==n:
        s.update(high=n,hash=x['sha256'],retry=None)
        return queue(s,x,data,c)
    if s['active'] and (s.get('result') or {}).get('day')!=data['dates'][-1]:
        return queue(s,s['active'],data,c)
    s['status']='monitoring' if version(s['active'])==n else 'retaining prior version'
def status(s):
    text='The firm · PAPER bridge · '+('FROZEN · ' if s['frozen'] else '')+s['status']
    text+='\nActive v%d · previous v%d · highest v%d'%(version(s['active']),version(s['previous']),s['high'])
    text+='\nFeed '+s.get('feed','pending')
    if s.get('result'):
        r=s['result']
        text+='\n'+r['day']+' · 400-session replay from $1000 · 3/10 bp per side'
        text+='\nEnd $%.2f / $%.2f · DD %.2f%% / %.2f%%'%(r['base'][0],r['stress'][0],r['base'][1],r['stress'][1])
        text+='\nModel weights '+str(r['plan'])[:400]
    return text+'\n!bridge check | history | freeze | resume | rollback confirm'
def command(s,cmd):
    if cmd=='history':return '\n'.join(s['history'][-10:]) or 'No changes'
    if cmd=='freeze':s['frozen']=True
    elif cmd=='resume':s['frozen']=False;s['next']=0
    elif cmd=='rollback confirm':
        if not s['previous']:return 'No previous release'
        undo(s)
    elif cmd=='check':
        if s['next']-time.time()<600:s['next']=0
        return status(s)
    else:return status(s)
    if s['frozen']:
        if s['pending']:s['retry']=s['pending']['version']
        clear(s);s['status']='paused'
    event(s,cmd);return status(s)
def phone(s):
    owner=os.environ['OWNER_ID'];require(owner.isdecimal(),'owner')
    def dm(path,data=None):return api('discord.com','/api/v10'+path,data)
    if not s.get('channel'):
        ch=dm('/users/@me/channels',dict(recipient_id=owner))
        require(ch['type']==1 and ch['id'].isdecimal(),'DM')
        s['channel']=ch['id']
    path='/channels/'+s['channel']+'/messages'
    def send(msg):dm(path,dict(content=msg[:1700],allowed_mentions={'parse':[]}))
    if 'cursor' not in s:
        s['cursor']=max([0]+[int(m['id']) for m in dm(path+'?limit=1')])
        s['notice']=True
    for m in sorted(dm(path+'?limit=50&after='+str(s['cursor'])),key=lambda m:int(m['id'])):
        author=m['author'];parts=m.get('content','').lower().split()
        if int(m['id'])<=s['cursor']:continue
        s['cursor']=int(m['id'])
        if author['id']==owner and not author.get('bot') and parts[:1]==['!bridge']:
            msg=command(s,' '.join(parts[1:]));persist(s);send(msg)
    if s.get('notice'):
        send(status(s)+'\n'+(s['history'] or ['Online'])[-1]);s['notice']=False
def monitor():
    s=load(STATE/'registry')
    while True:
        before=raw(s)
        try:phone(s)
        except Exception as exc:print('Discord',type(exc).__name__,flush=True)
        try:tick(s)
        except Exception as exc:
            msg=str(exc) if type(exc)==ValueError and len(str(exc))<55 else type(exc).__name__
            s['status']='waiting · '+msg
            if s['status']!=s.get('last_error'):event(s,s['status']);s['last_error']=s['status']
        if raw(s)!=before:persist(s)
        time.sleep(15)
def units():
    common="""[Unit]
Description=The firm isolated research bridge
[Service]
NoNewPrivileges=yes
CapabilityBoundingSet=
ProtectSystem=strict
ProtectHome=yes
PrivateDevices=yes
RestrictSUIDSGID=yes
RestrictNamespaces=yes
LockPersonality=yes
Nice=15
UMask=0027
MemoryMax=96M
TasksMax=4
CPUQuota=35%
"""
    run='ExecStart=/usr/bin/python3 -ISBu /opt/firm-bridge/bridge.py '
    feed=common+"""Type=oneshot
User=firm-os
Group=firm-bridge
PrivateNetwork=yes
ReadWritePaths=/var/lib/firm-bridge/feed
"""+run+'export\n'
    bot=common+"""User=firm-bridge
Group=firm-bridge
ReadWritePaths=/var/lib/firm-bridge/control
EnvironmentFile=/etc/firm-os/dm
Restart=on-failure
RestartSec=45
"""+run+"""monitor
[Install]
WantedBy=multi-user.target
"""
    lab=common+"""Type=oneshot
User=firm-bridge-lab
RootDirectory=/opt/firm-bridge/jail
BindReadOnlyPaths=/usr:/usr /var/lib/firm-bridge/control/inbox:/incoming
PrivateNetwork=yes
PrivateIPC=yes
ProtectProc=invisible
ProcSubset=pid
RestrictAddressFamilies=none
SystemCallFilter=~@mount @privileged @reboot @swap @raw-io @debug @network-io
LimitFSIZE=1048576
LimitCORE=0
TimeoutStartSec=60
TimeoutStopSec=3
StandardOutput=truncate:/var/lib/firm-bridge/answer
StandardError=null
ExecStart=/usr/bin/python3 -ISB /bridge.py worker
"""
    def timer(t):
        return '[Timer]\nOnBootSec=30s\nOnUnitActiveSec='+t+'\nAccuracySec=3s\n[Install]\nWantedBy=timers.target\n'
    return {'firm-bridge.service':bot,'firm-bridge-feed.service':feed,'firm-bridge-feed.timer':timer('10min'),'firm-bridge-lab.service':lab,'firm-bridge-lab.timer':timer('60s')}
def install():
    import pwd
    require(os.getuid()==0 and sys.version_info>=(3,11),'requires Ubuntu with Python 3.11+ and root')
    pwd.getpwnam('firm-os')
    require(V1.is_dir() and Path('/etc/firm-os/dm').is_file(),'OS prerequisite')
    system=Path('/etc/systemd/system')
    require(not any(os.path.lexists(x) for x in [APP,ROOT]+[system/k for k in units()]),'bridge paths already exist, refusing overwrite')
    os.umask(0o022)
    def call(*a):subprocess.run(a,check=True)
    user='firm-bridge';lab=user+'-lab'
    for u in (user,lab):
        try:pwd.getpwnam(u)
        except KeyError:continue
        raise ValueError('account already exists')
    for u in (user,lab):call('useradd','--system','--user-group','--no-create-home','--shell','/usr/sbin/nologin',u)
    jail=APP/'jail'
    for d in [APP,jail,jail/'usr',jail/'incoming',jail/'dev',jail/'proc',jail/'sys',jail/'run',jail/'tmp',jail/'etc',jail/'home',jail/'root',jail/'var',ROOT,ROOT/'feed',STATE,INBOX]:d.mkdir()
    for d in ('lib','lib64','bin'):(jail/d).symlink_to('usr/'+d)
    (jail/'BRIDGE_SANDBOX').touch()
    for p in (APP,jail):shutil.copyfile(__file__,p/'bridge.py')
    (ROOT/'answer').touch()
    persist(initial());clear({})
    for p,u,m in [(ROOT/'answer','root',0o640),(ROOT/'feed','firm-os',0o750),(STATE,user,0o700),(STATE/'registry',user,0o600),(INBOX,user,0o755)]:
        shutil.chown(p,u,user);p.chmod(m)
    for k,v in units().items():(system/k).write_text(v)
    call('systemd-analyze','verify',*[str(system/k) for k in units()])
    call('systemctl','daemon-reload')
    call('systemctl','start','firm-bridge-feed.service','firm-bridge-lab.service')
    targets=['firm-bridge-feed.timer','firm-bridge-lab.timer','firm-bridge.service']
    call('systemctl','enable','--now',*targets)
    for k in targets:call('systemctl','is-active',k)
    print('Bridge installed. Check !bridge in owner DM. Activation pending verified snapshot and two passes.')
if __name__=='__main__':
    {'install':install,'monitor':monitor,'worker':decisions,'export':export}[sys.argv[1]]()
