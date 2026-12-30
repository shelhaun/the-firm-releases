"""The firm status reporter. Stdlib only. Does not execute repository code."""
import datetime as dt, hashlib, http.client, json, os, re, subprocess, sys, time
from pathlib import Path
from getpass import getpass
BASE='/repos/shelhaun/the-firm-releases'
CTX='firm/paper-bridge'
ROOT=Path('/var/lib/firm-bridge')
KEY=Path('/etc/firm-status/token')
APP=Path('/opt/firm-status/reporter.py')
UNITS=Path('/etc/systemd/system')
def need(ok,msg):
    if not ok:raise ValueError(msg)
def api(path,token=None,data=None):
    h={'User-Agent':'firm-status','Accept':'application/vnd.github+json'}
    if token:h['Authorization']='Bearer '+token
    if data:h['Content-Type']='application/json'
    c=http.client.HTTPSConnection('api.github.com',timeout=10)
    try:
        c.request('POST' if data else 'GET',path,json.dumps(data) if data else None,h)
        r=c.getresponse()
        need(r.status==(201 if data else 200),'GitHub HTTP '+str(r.status))
        b=r.read(500001);need(len(b)<=500000,'size')
        return json.loads(b)
    finally:c.close()
def read(p):
    need(p.stat().st_size<8000000,'size')
    return json.loads(p.read_bytes())
def classify(s,f,ref,now,age,alive):
    previous=(s.get('previous') or {}).get('version',0)
    active=s.get('active') or {}
    v=active.get('version',0)
    need(all(type(x)==int and 0<=x<=999999 for x in [v,previous]),'version')
    label=f'active={v} previous={previous} '
    if not alive:return 'error',label+'offline'
    if s['frozen'] is not False:return 'failure',label+'frozen'
    if s['pending'] is not None:return 'pending',label+'testing'
    if s['status'].startswith('quarantined'):return 'failure',label+'quarantined'
    if not 0<=age<=1200 or not 0<=s['next']-now<=930:return 'error',label+'stale'
    if f.get('status')!='ready' or not v:return 'pending',label+'waiting'
    if s['feed']!=f'main {ref[:12]} · v{v}':return 'pending',label+'sync'
    if s['status'] not in ('verified','monitoring'):return 'error',label+'unverified'
    need(s['identity']==[1518424462,263348376] and s['high']==v and active['schema']=='paper-plan-1','origin')
    digest=hashlib.sha256(active['source'].encode()).hexdigest()
    need(digest==s['hash']==active['sha256'],'hash')
    r=s['result'];day=dt.date.fromisoformat(r['day'])
    need(re.fullmatch('[0-9a-f]{64}',r['trace']) and len(r['base'])==len(r['stress'])==2,'result')
    if day.isoformat()!=f['dates'][-1] or not 0<=(dt.datetime.fromtimestamp(now,dt.timezone.utc).date()-day).days<=5:return 'pending',label+'snapshot'
    return 'success',label+f'verified day={day} sha256={digest}'
def report():
    token=(Path(os.environ['CREDENTIALS_DIRECTORY'])/'token').read_text().strip()
    ref=api(BASE+'/git/ref/heads/main')['object']['sha']
    need(re.fullmatch('[a-f0-9]{40}',ref),'ref')
    now=time.time()
    try:
        p=ROOT/'feed/prices'
        alive=subprocess.run(['systemctl','is-active','--quiet','firm-bridge.service'],timeout=5).returncode==0
        state,desc=classify(read(ROOT/'control/registry'),read(p),ref,now,now-p.stat().st_mtime,alive)
    except Exception:state,desc='error','status unavailable'
    cache=Path('/var/lib/firm-status/sent')
    old=read(cache) if cache.exists() else {}
    # Refresh on change, every 15 minutes during initial commissioning, then twice daily.
    interval=900 if now-(APP.stat().st_mtime)<86400 else 43200
    if old.get('key')==[ref,state,desc] and 0<=now-old['at']<interval:return
    r=api(BASE+'/statuses/'+ref,token,dict(context=CTX,state=state,description=desc))
    need(r['context']==CTX and r['state']==state and r['creator']['id']==263348376,'unexpected receipt')
    tmp=cache.with_suffix('.tmp');tmp.write_text(json.dumps(dict(at=now,key=[ref,state,desc])));tmp.replace(cache)
    print('GitHub confirmed',state,desc)
SERVICE="""[Unit]
Description=The firm paper bridge status
After=network-online.target
[Service]
Type=oneshot
User=firm-bridge
Group=firm-bridge
LoadCredential=token:/etc/firm-status/token
StateDirectory=firm-status
StateDirectoryMode=0700
UMask=0077
ProtectSystem=strict
ProtectHome=yes
NoNewPrivileges=yes
PrivateDevices=yes
PrivateTmp=yes
CapabilityBoundingSet=
RestrictNamespaces=yes
MemoryMax=64M
TimeoutStartSec=50
ExecStart=/usr/bin/python3 -ISB /opt/firm-status/reporter.py report
"""
TIMER="""[Timer]
OnBootSec=2min
OnUnitActiveSec=2min
AccuracySec=10s
[Install]
WantedBy=timers.target
"""
def install():
    need(os.geteuid()==0 and (ROOT/'control/registry').is_file(),'requires root and bridge')
    os.umask(0o077)
    paths={APP:Path(__file__).read_bytes(),UNITS/'firm-status.service':SERVICE.encode(),UNITS/'firm-status.timer':TIMER.encode()}
    for p,b in paths.items():need(not p.exists() or p.read_bytes()==b,'conflicting files')
    need(sys.stdin.isatty(),'use ssh -t')
    t=getpass('GitHub fine-grained status token (hidden): ').strip()
    need(re.fullmatch('github_pat_[A-Za-z0-9_]+',t),'expected fine-grained token')
    need(api('/user',t)['id']==263348376 and api(BASE,t)['id']==1518424462,'wrong account')
    KEY.parent.mkdir(exist_ok=True,mode=0o700)
    tmp=KEY.with_suffix('.new');tmp.write_text(t);tmp.chmod(0o600);tmp.replace(KEY)
    APP.parent.mkdir(exist_ok=True);APP.parent.chmod(0o755)
    for p,b in paths.items():
        if not p.exists():p.write_bytes(b)
        p.chmod(0o644)
    def call(*args):subprocess.run(['systemctl',*args],check=True)
    call('daemon-reload');call('start','firm-status.service');call('enable','--now','firm-status.timer')
    print('Reporter enabled. Latest receipt:',read(Path('/var/lib/firm-status/sent'))['key'][1:])
if __name__=='__main__':
    try:{'install':install,'report':report}[sys.argv[1]]()
    except Exception as e:
        print('Status reporter stopped:',str(e) if type(e)==ValueError else type(e).__name__);sys.exit(1)
