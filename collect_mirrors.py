"""Collect pinned listing snapshots and adjusted KRX stock series from public mirrors."""
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import quote
from urllib.request import urlopen

CATALOG = "https://raw.githubusercontent.com/FinanceData/fdr_krx_data_cache/0d655102b0ea9da44a51831f65e26307097ba4da/data/listing"
CATALOG_DATE = "2026-12-01"
PRICE_REPO = "ChaneHaDa/krx-json-data"
PRICE_REVISION = "6e1eba95f300482039ee5adcfbf0b1e0979cbfc5"
PRICE_BASE = f"https://raw.githubusercontent.com/{PRICE_REPO}/{PRICE_REVISION}"
TREE = f"https://api.github.com/repos/{PRICE_REPO}/git/trees"
ETF_BASE = "https://raw.githubusercontent.com/starpilpython/stock_dashboard/2f4f092fc909eebf6a136d7f0cfa03b5d0699b25/data"
ETF_CHANGES = "https://raw.githubusercontent.com/se2in/ETF_KRX/2ae69559f2e8771df7fc993562f073270f4d8ecd/docs/index.html"
DART_BASE = "https://raw.githubusercontent.com/eddmpython/dartlab/a08326ea06c003bcfaad886523083788bb2484aa/tests/fixtures/dart/scan/report"
FTC = ("https://raw.githubusercontent.com/yoorobo/chaebol-explorer/9dbc39caeef45c296868f085c1ab9d94d604e546/"
       "infra/source/ftc/2025-stock-ownership/normalized/appendix-2-internal-shareholding-by-group-company.xlsx")
PREFIX = "AdjustedPrice/pykrx/source=pykrx/asset_type=STOCK"


def read(url):
    with urlopen(url, timeout=90) as response:
        return response.read()


def price_paths(last_month=(2024, 12)):
    tree = PRICE_REVISION
    for part in PREFIX.split("/"):
        nodes = json.loads(read(f"{TREE}/{tree}"))["tree"]
        tree = next(item["sha"] for item in nodes if item["path"] == part and item["type"] == "tree")
    data = json.loads(read(f"{TREE}/{tree}?recursive=1"))
    if data["truncated"]:
        raise ValueError("Adjusted price tree is truncated")
    for item in data["tree"]:
        path = item["path"]
        match = re.fullmatch(r"year=(\d{4})/month=(\d{2})/[^/]+\.parquet", path)
        if match and (2014, 12) <= tuple(map(int, match.groups())) <= last_month:
            yield path


def fetch_price(path, git_dir):
    target = Path("data/adjusted") / path
    target.parent.mkdir(parents=True, exist_ok=True)
    pointer = read(f"{PRICE_BASE}/{quote(PREFIX + '/' + path)}")
    expected = re.search(rb"^oid sha256:([0-9a-f]{64})$", pointer, re.M)[1].decode()
    if target.exists():
        with target.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() == expected:
                return
    data = subprocess.check_output(["git", "lfs", "smudge"], input=pointer, cwd=git_dir, timeout=120)
    if hashlib.sha256(data).hexdigest() != expected or not data.startswith(b"PAR1"):
        raise ValueError(f"Could not verify LFS Parquet payload for {path}")
    target.write_bytes(data)


def main():
    Path("data").mkdir(exist_ok=True)
    for name in ("krx", "desc", "delisting"):
        Path(f"data/{name}.csv").write_bytes(read(f"{CATALOG}/{name}/{CATALOG_DATE}.csv"))
    for url in (f"{ETF_BASE}/etf_master.csv", f"{ETF_BASE}/etf_pdf_valid392.csv",
                f"{DART_BASE}/majorHolder.parquet", f"{DART_BASE}/dividend.parquet", FTC):
        target = Path("data") / url.rsplit("/", 1)[-1]
        if not target.exists():
            target.write_bytes(read(url))
    (Path("data") / "etf-changes.html").write_bytes(read(ETF_CHANGES))
    paths = list(price_paths())
    if not paths:
        raise ValueError("No adjusted price paths")
    with tempfile.TemporaryDirectory() as git_dir:
        subprocess.run(["git", "init", "-q"], cwd=git_dir, check=True)
        subprocess.run(["git", "remote", "add", "origin", f"https://github.com/{PRICE_REPO}.git"],
                       cwd=git_dir, check=True)
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda path: fetch_price(path, git_dir), paths))
    Path("data/adjusted_manifest.json").write_text(json.dumps(paths))
    print(f"Verified {len(paths)} adjusted price files")


if __name__ == "__main__":
    main()
