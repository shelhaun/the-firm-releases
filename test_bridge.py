import datetime,io,contextlib,json,tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
import bridge as b
class Tests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup)
        p=Path(t.name);self.p=p
        for k,v in dict(ROOT=p,STATE=p/'control',INBOX=p/'control/inbox',V1=p/'os').items():
            v.mkdir(exist_ok=True);q=patch.object(b,k,v);q.start();self.addCleanup(q.stop)
        (p/'feed').mkdir()
        end=datetime.date.today()
        days=[end-datetime.timedelta(days=i) for i in range(599,-1,-1)]
        d={k:[[day.toordinal(),100+i,102+i,99+i,101+i] for i,day in enumerate(days)] for k in b.SYMS}
        dates=list(map(str,days))
        b.save(b.V1/'latest.json',dict(series=d,dates=dates,day=dates[-1],digest=b.sha(json.dumps([dates,d],sort_keys=True))))
        b.export();self.s=b.initial()
        self.x=b.load(Path('bridge.json'))
        self.assertEqual(b.check(self.x)['sha256'],b.FIRST)
        q=patch.object(b,'github',side_effect=lambda s:(self.x,'a'*40));self.gh=q.start();self.addCleanup(q.stop)
    def runpass(self):
        f=io.StringIO()
        with patch.object(b,'Path',side_effect=lambda s:b.INBOX/'job' if s=='/incoming/job' else b.V1/'latest.json'),patch.object(b.os,'getuid',return_value=1001),contextlib.redirect_stdout(f):
            b.decisions()
        (self.p/'answer').write_text(f.getvalue());b.tick(self.s)
    def launch(self):
        b.tick(self.s);self.runpass();self.assertIsNone(self.s['active']);self.runpass()
    def test_activate(self):
        self.launch();self.assertEqual(self.s['active'],self.x)
        self.assertGreater(self.s['result']['base'][0],self.s['result']['stress'][0])
    def test_hash(self):
        self.assertEqual(self.x['sha256'],b.FIRST)
        with self.assertRaises(ValueError):b.check(dict(self.x,source='bad'))
    def test_bad_weights(self):
        for w in [{'X':0},{'SPY':-1},{'GLD':True},{'XLK':1,'IWM':.5},{'QQQ':float('nan')}]:
            with self.assertRaises(ValueError):b.validate(w)
    def test_revert(self):
        self.launch();self.x['version']=2;self.s['next']=0
        # Copy different release objects as in real HTTP responses.
        self.s['active']=dict(self.x,version=1)
        b.tick(self.s);self.runpass();self.runpass()
        b.command(self.s,'rollback confirm')
        self.assertTrue(self.s['frozen']);self.assertEqual(self.s['active']['version'],1)
        b.command(self.s,'resume');b.tick(self.s);self.assertEqual(self.s['pending']['version'],1)
    def test_timeout(self):
        b.tick(self.s);self.s['pending']['until']=0;b.tick(self.s)
        self.assertIsNone(self.s['active']);self.assertIsNone(self.s['pending'])
    def test_bad_answer(self):
        b.tick(self.s);b.save(self.p/'answer',dict(id=self.s['pending']['id'],plans=[]));b.tick(self.s)
        self.assertIn('quarantined',self.s['status'])
    def test_freeze(self):
        b.command(self.s,'freeze');b.tick(self.s);self.gh.assert_not_called()
    def test_source_pause(self):
        (b.V1/'freeze').touch();b.export()
        with self.assertRaises(ValueError):b.inputs()
    def test_other_dm(self):
        self.s.update(cursor=1,channel='123')
        with patch.dict(os.environ,OWNER_ID='123'),patch.object(b,'api',return_value=[dict(id='2',author={'id':'789'},content='!bridge freeze')]):b.phone(self.s)
        self.assertFalse(self.s['frozen'])
    def test_units(self):
        u=b.units();self.assertTrue(all(k.startswith('firm-bridge') for k in u))
        lab=u['firm-bridge-lab.service']
        self.assertNotIn('EnvironmentFile',lab);self.assertIn('PrivateNetwork=yes',lab);self.assertIn('RootDirectory=',lab)
class Origin(unittest.TestCase):
    def test_origin(self):
        body=Path('bridge.json').read_bytes()
        responses=[dict(full_name=b.REPO,fork=False,archived=False,id=1518424462,owner=dict(id=263348376)),dict(object=dict(type='commit',sha='a'*40)),[dict(author=dict(id=263348376))],dict(type='file',path='bridge.json',encoding='base64',content=b.base64.b64encode(body),size=len(body))]
        with patch.object(b,'api',side_effect=responses):
            self.assertEqual(b.github({})[0]['version'],1)
        responses[2]=[dict(author=None)]
        with patch.object(b,'api',side_effect=responses),self.assertRaises(ValueError):b.github({})
if __name__=='__main__':unittest.main()
