"""Fetch the raw 2025 file and the six verified adjusted monthly partitions."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import tempfile

from collect import download
from collect_mirrors import PRICE_REPO, fetch_price, price_paths


def main():
    download(2025)
    paths = [path for path in price_paths((2025, 6)) if path.startswith("year=2025/")]
    if len({path.split("/")[1] for path in paths}) != 6:
        raise ValueError("The adjusted mirror must cover all six months")
    with tempfile.TemporaryDirectory() as git_dir:
        subprocess.run(["git", "init", "-q"], cwd=git_dir, check=True)
        subprocess.run(["git", "remote", "add", "origin", f"https://github.com/{PRICE_REPO}.git"],
                       cwd=git_dir, check=True)
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(lambda path: fetch_price(path, git_dir), paths))
    Path("data/june_manifest.json").write_text(json.dumps(paths))


if __name__ == "__main__":
    main()
