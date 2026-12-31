"""Run from the checkout. No install, live credentials, database or API calls."""
import io
import subprocess
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent
bundle = io.BytesIO()
with zipfile.ZipFile(bundle, "w") as archive:
    for source in sorted(root.glob("*.py")):
        archive.write(source, source.name)
    archive.write(root / "admin.js", "admin.js")

script = """
import io,os,sys,zipfile,tempfile,unittest,runpy
from pathlib import Path
with tempfile.TemporaryDirectory() as tmp:
    with zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())) as archive:
        archive.extractall(tmp)
    sys.path.insert(0,tmp)
    os.chdir(tmp)
    import build
    os.chdir('/app/backend')
    exec(build.probe)
    os.chdir(tmp)
    revision=_running_core_revision()
    if not revision:
        raise SystemExit('Missing MiniShop revision')
    runtime=dict(python='%d.%d'%sys.version_info[:2],system=platform.system().lower(),machine=platform.machine().lower())
    data,manifest=build.build(runtime,revision,False,100,build.Ed25519PrivateKey.generate())
    os.chdir('/app/backend')
    exec(build.verify.replace('data=sys.stdin.buffer.read()', ''))
    from bot.app.web.webapp.billing_payments import _require_user_id,_json_error,_sale_mode_base
    from bot.plugins.spec import WorkerTaskSpec
    from polarnet_allocator import monitor, checkout
    os.chdir(tmp)
    runpy.run_path('check.py')
    suite=unittest.defaultTestLoader.discover(tmp)
    if not suite.countTestCases() or not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit('Test failure')
    print('VERIFIED',revision,manifest['version'])
"""
if __name__ == "__main__":
    revisions = set()
    for role in ("backend", "worker"):
        name = "remnawave-minishop-" + role + "-1"
        print("Checking", name, flush=True)
        result = subprocess.run(["docker","exec","-i","-w","/app/backend",name,
                                 "python","-B","-c",script],input=bundle.getvalue(),
                                stdout=subprocess.PIPE,timeout=90)
        print(result.stdout.decode(),flush=True)
        result.check_returncode()
        revisions.add(result.stdout.decode().splitlines()[-1])
    if len(revisions)!=1 or not revisions.pop().startswith("VERIFIED "):
        sys.exit("Backend and worker revisions must match")
    print("PASS: backend + worker. Nothing installed.")
