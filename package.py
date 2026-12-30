"""Build a release from a reviewed module. No credentials needed."""
import json,hashlib,sys,pathlib
source=pathlib.Path(sys.argv[1]).read_text(encoding='utf-8-sig')
compile(source,'module','exec')
version=int(sys.argv[2])
if not (1<=version<=999999 and len(source.encode())<=48000):raise ValueError('bounds')
release=dict(schema='paper-plan-1',version=version,source=source,sha256=hashlib.sha256(source.encode()).hexdigest())
pathlib.Path('bridge.json').write_text(json.dumps(release,indent=2)+'\n')
print(release['sha256'])
