#!/usr/bin/env python3
"""Mirror only already-public static files from the production atlas."""
import concurrent.futures
import json
import pathlib
import shutil
import urllib.request
from urllib.parse import quote, urlparse
import sys

BASE = "https://mining-innovation-atlas-live.pages.dev/"
ROOT = pathlib.Path("public")
ROOT.mkdir(exist_ok=True)
BASELINE = json.loads(pathlib.Path("public-files.json").read_text())["files"]

def allowed(path):
    p = pathlib.PurePosixPath(path)
    return (path == "index.html" or (path.startswith("assets/") and
            p.suffix.lower() in {".js", ".css", ".json", ".geojson", ".ttf", ".txt", ".md"})) and not p.is_absolute() and ".." not in p.parts and "\\" not in path

def get(path):
    request = urllib.request.Request(BASE + quote(path, safe="/"), headers={"User-Agent": "Atlas-Public-Mirror/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response:
        if urlparse(response.url).hostname != urlparse(BASE).hostname:
            raise ValueError("Unexpected redirect")
        data = response.read(16 * 1024 * 1024 + 1)
    if len(data) > 16 * 1024 * 1024:
        raise ValueError("File too large: " + path)
    return data

def sync(path):
    if not allowed(path):
        raise ValueError("Invalid public path: " + path)
    data = get(path)
    if path != "index.html" and data.lstrip().lower().startswith((b"<!doctype html", b"<html")):
        raise ValueError("HTML fallback instead of asset: " + path)
    dst = ROOT / path
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(data)

def validate():
    html = (ROOT / "index.html").read_text()
    assert "اطلس" in html and "assets/app.js" in html
    data = (ROOT / "assets" / "companies.js").read_text()
    assert data.startswith("window.COMPANIES=")
    assert len(json.loads(data.split("=", 1)[1].strip().rstrip(";"))) > 0
    (ROOT / ".nojekyll").touch()

if "--snapshot" in sys.argv:
    for path in BASELINE:
        if not allowed(path): raise ValueError(path)
        dst = ROOT / path
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dst)
else:
    manifest = json.loads(get("public-files.json"))
    files = manifest["files"]
    if manifest.get("schema") != 1 or not isinstance(files, list) or not 1 <= len(files) <= 500 or len(files) != len(set(files)) or not all(isinstance(p,str) and allowed(p) for p in files):
        raise ValueError("Invalid manifest")
    if not {"index.html","assets/app.js","assets/companies.js","assets/style.css"}.issubset(files):
        raise ValueError("Missing core atlas files")
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        list(pool.map(sync, files))
    if (ROOT / "index.html").read_bytes() != get("index.html"):
        raise ValueError("Upstream changed during sync; try next run")
validate()
print("Atlas validated; ready for publication.")
