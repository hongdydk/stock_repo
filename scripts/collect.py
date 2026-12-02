"""Download the immutable KRX-derived FinanceData mirror used in this study."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import urlopen
import shutil

REVISION = "17e877a031e4292aeee91e01dfa28a44c02298f3"
BASE = f"https://raw.githubusercontent.com/FinanceData/marcap/{REVISION}/data"
YEARS = tuple(range(2014, 2025))


def download(year):
    target = Path("data") / f"marcap-{year}.parquet"
    if target.exists():
        return
    temp = target.with_suffix(".part")
    try:
        with urlopen(f"{BASE}/{target.name}", timeout=90) as response, temp.open("wb") as output:
            shutil.copyfileobj(response, output)
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


if __name__ == "__main__":
    Path("data").mkdir(exist_ok=True)
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(download, YEARS))
