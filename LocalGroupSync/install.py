"""Generate a private config, extension folder and launchd plist. No credentials in source."""
import os,sys,shutil,plistlib
from pathlib import Path
from relay import ROOT,save,secrets,json
os.umask(0o077)
here=Path(__file__).resolve().parent
ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
dest=ROOT/'Extension'
dest.mkdir(mode=0o700,exist_ok=True)
config=ROOT/'config.json'
names=sys.argv[1:]
if not names:raise SystemExit('Pass one or more group names.')
if config.exists():
    cfg=json.loads(config.read_text())
    if names==['*']:
        cfg['names']=names
        save(config,cfg)
    if cfg['names']!=names:raise SystemExit('Existing selection differs. No change made.')
else:
    cfg={'chrome':secrets.token_hex(32),'zigzag':secrets.token_hex(32),'names':names}
    save(config,cfg)
def options(client):return {'names':names,'token':cfg[client]}
save(dest/'manifest.json',{'name':'Local Tab Group Sync','description':'Native group sync with Zigzag Dev on this Mac','version':'1.1.0','manifest_version':3,
    'action':{'default_popup':'popup.html','default_title':'Local Tab Group Sync'},'permissions':['tabs','tabGroups','storage','alarms'],
    'host_permissions':['http://127.0.0.1/*'],'background':{'service_worker':'worker.js'},
    'content_security_policy':{'extension_pages':"default-src 'none'; script-src 'self'; object-src 'none'; connect-src http://127.0.0.1:18649"}})
(dest/'options.js').write_text('const CONFIG='+json.dumps(options('chrome'))+';\n')
for asset in ('worker.js','popup.html','popup.js'):shutil.copyfile(here/asset,dest/asset)
shutil.copyfile(here/'relay.py',ROOT/'relay.py')
profile=Path(os.environ.get('ZIGZAG_DATA_DIR',Path.home()/'Library/Application Support/Zigzag Dev'))
profile.mkdir(mode=0o700,parents=True,exist_ok=True)
save(profile/'LocalGroupSync.json',options('zigzag'))
name='local.zigzag.tabgroups'
with open(ROOT/(name+'.plist'),'wb') as f:
    plistlib.dump(dict(Label=name,ProgramArguments=[sys.executable,str(ROOT/'relay.py')],RunAtLoad=True,KeepAlive=True,ThrottleInterval=20,ProcessType='Background'),f)
