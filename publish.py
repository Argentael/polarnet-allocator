"""Publish only the signed beta package and index. No credentials in the worktree."""
import base64
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT=Path(__file__).resolve().parent
VERSION="0.3.0-beta.1"
NAME=f"polarnet-allocator-{VERSION}.zip"
INDEX="minishop-plugin.json"
REMOTE="https://github.com/Argentael/polarnet-allocator.git"


def validate(root, key_path):
    index=(root/INDEX).read_bytes()
    package=(root/NAME).read_bytes()
    if json.loads(index)!=dict(schema_version=1,version=VERSION,artifact=NAME,
                              sha256=hashlib.sha256(package).hexdigest()):
        raise ValueError("Invalid index")
    key=Ed25519PrivateKey.from_private_bytes(key_path.read_bytes()).public_key()
    with zipfile.ZipFile(io.BytesIO(package)) as z:
        manifest=z.read("plugin.json")
        key.verify(z.read("signatures/ed25519.sig"),manifest)
        m=json.loads(manifest)
        if (m["id"]!="polarnet-allocator" or m["version"]!=VERSION or
            m["publisher_public_key"]!=base64.b64encode(key.public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()):
            raise ValueError("Publisher or version mismatch")
        if sorted(z.namelist())!=sorted([*m["files"],"plugin.json","signatures/ed25519.sig"]):
            raise ValueError("Unexpected archive contents")
        for path,digest in m["files"].items():
            if hashlib.sha256(z.read(path)).hexdigest()!=digest:
                raise ValueError("Package integrity failure")
    return {INDEX:index,NAME:package}


def publish(files,remote):
    with tempfile.TemporaryDirectory() as d:
        def git(*args):
            return subprocess.run(["git","-C",d,*args],check=True,stdout=subprocess.PIPE,text=True).stdout
        git("init","-q","-b","minishop")
        if git("ls-remote","--heads",remote,"refs/heads/minishop").strip():
            git("fetch","--depth=1",remote,"refs/heads/minishop")
            existing=git("ls-tree","--name-only","FETCH_HEAD").splitlines()
            if any(name!=INDEX and not (name.startswith("polarnet-allocator-") and name.endswith(".zip")) for name in existing):
                raise ValueError("Unexpected files on minishop branch")
            git("reset","--soft","FETCH_HEAD")
        for name,data in files.items():
            (Path(d)/name).write_bytes(data)
        git("add","--",INDEX,NAME)
        git("-c","user.name=POLARNET","-c","user.email=polarnet@users.noreply.github.com",
            "commit","-m",f"v{VERSION} — Publish signed MiniShop package")
        git("push",remote,"HEAD:refs/heads/minishop")


if __name__=="__main__":
    files=validate(ROOT,Path.home()/".polarnet-allocator.key")
    print("Signed package verified.",flush=True)
    if sys.argv[1:]==["--push"]:
        publish(files,REMOTE)
    elif sys.argv[1:]:
        sys.exit("Use --push to publish to the minishop branch")
