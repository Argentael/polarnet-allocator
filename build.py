import os,subprocess,sys,platform,base64,json,hashlib,io,zipfile,uuid
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
os.chdir(Path(__file__).resolve().parent)
def docker(role,script,data=b''):
    return subprocess.run(['docker','exec','-i','-w','/app/backend','remnawave-minishop-'+role+'-1','python','-B','-c',script],input=data,stdout=subprocess.PIPE,check=True).stdout.decode().strip()
def sha(x):return hashlib.sha256(x).hexdigest()
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def build(runtime,rev,enabled,limit,key):
    if enabled: raise ValueError('Beta starts in simulation')
    pub=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
    prefix='backend/polarnet_allocator/'
    files={prefix+'__init__.py':Path('plugin.py').read_bytes(),prefix+'discovery.py':Path('discovery.py').read_bytes(),prefix+'policy.py':Path('policy.py').read_bytes(),prefix+'allocation.py':Path('allocation.py').read_bytes(),prefix+'settings.py':f'LIMIT={limit}\n'.encode()}
    for module in ("monitor.py","checkout.py","telegram_ui.py","runtime.py"):
        files[prefix+module]=Path(module).read_bytes()
    files["frontend/admin.js"]=Path("admin.js").read_bytes()
    m=dict(frontend=dict(entry="admin.js",settings_tabs=[dict(id="allocator",view="allocator",label="POLARNET Allocator",order=10)]),schema_version=1,id='polarnet-allocator',version='0.3.0-beta.3',publisher='polarnet',publisher_public_key=base64.b64encode(pub).decode(),publisher_fingerprint=sha(pub),plugin_api=1,frontend_host_api=1,core_revision=rev,runtime=runtime,backend=dict(entry_point='polarnet_allocator:Allocator'),files={p:sha(b) for p,b in files.items()})
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,'w') as z:
        for p,b in files.items():z.writestr(p,b)
        z.writestr('plugin.json',canonical(m))
        z.writestr('signatures/ed25519.sig',key.sign(canonical(m)))
    return buf.getvalue(),m
probe="""import sys,platform,json
from bot.plugins.packages import _running_core_revision
from db.models import Subscription
assert Subscription.__tablename__=='subscriptions'
assert all(hasattr(Subscription,k) for k in ('user_id','is_active','suspended_at','end_date'))
print(json.dumps([dict(python='%d.%d'%sys.version_info[:2],system=platform.system().lower(),machine=platform.machine().lower()),_running_core_revision()]))"""
verify="""import sys,tempfile,zipfile,io
from pathlib import Path
from bot.plugins.packages import inspect_archive
from bot.plugins.spec import validate_plugin_api_compatibility
data=sys.stdin.buffer.read()
with tempfile.TemporaryDirectory() as d:
    c=inspect_archive(Path(d),data)
    assert c.reason=='publisher_not_trusted'
    with zipfile.ZipFile(io.BytesIO(data)) as z:z.extractall(d)
    sys.path.insert(0,d+'/backend')
    from polarnet_allocator import Allocator, monitor, checkout, telegram_ui
    from bot.services.account_roles import is_admin
    from db.dal.user_reads_dal import get_user_by_telegram_id
    validate_plugin_api_compatibility(Allocator())
    from db.migrator import validate_migration_chains
    validate_migration_chains({Allocator.name:Allocator().migrations()})
    print('Package and imports OK')"""
if __name__=='__main__':
    roles=['backend','worker']
    info=[json.loads(docker(r,probe).splitlines()[-1]) for r in roles]
    print(info)
    if info[0]!=info[1] or not info[0][1]:sys.exit('Need matching build commits')
    cfg=json.loads(Path('config.json' if Path('config.json').exists() else 'config.example.json').read_text())
    if "--lab-allocate" in sys.argv: sys.exit("Use admin settings to activate beta")
    enabled=False
    limit=cfg['limit']
    if type(limit)!=int or not 1<=limit<=100000:sys.exit('Invalid configuration')
    if '--sign' not in sys.argv:
        data,_=build(*info[0],enabled,limit,Ed25519PrivateKey.generate())
        for role in roles:print(role,docker(role,verify,data))
        sys.exit(0)
    os.umask(0o077)
    path=Path.home()/'.polarnet-allocator.key'
    if not path.exists():
        with path.open('xb') as f:f.write(os.urandom(32))
    data,m=build(*info[0],enabled,limit,Ed25519PrivateKey.from_private_bytes(path.read_bytes()))
    for role in roles:print(role,docker(role,verify,data))
    artifact='polarnet-allocator-0.3.0-beta.3.zip'
    Path(artifact).write_bytes(data)
    Path("minishop-plugin.json").write_bytes(canonical(dict(schema_version=1,
        version=m["version"],artifact=artifact,sha256=sha(data))))
    print("GitHub package:",artifact,"+ minishop-plugin.json")
    print("Public key",m["publisher_public_key"],"Fingerprint",m["publisher_fingerprint"])
