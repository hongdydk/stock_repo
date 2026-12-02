"""Normalize the published catalog, ownership, price, and fund snapshots."""
from html import unescape
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

from collect_mirrors import CATALOG, CATALOG_DATE, DART_BASE, ETF_BASE, ETF_CHANGES, FTC, PRICE_BASE, PREFIX

DATA = Path("data")
MARKETS = ["KOSPI", "KOSDAQ"]


def catalog():
    current = pd.read_csv(DATA / "krx.csv", dtype={"Code": str})
    current["Market"] = current.Market.replace("KOSDAQ GLOBAL", "KOSDAQ")
    current = current[current.Market.isin(MARKETS)].copy()
    desc = pd.read_csv(DATA / "desc.csv", dtype={"Code": str})
    current = current.merge(desc[["Code", "Industry", "ListingDate", "Region"]], on="Code", validate="1:1")
    historical = pd.read_csv(DATA / "delisting.csv", dtype={"Symbol": str}).rename(columns={"Symbol": "Code"})
    historical = historical[
        historical.Market.isin(MARKETS) & historical.ListingDate.le("2024-12-30")
        & historical.DelistingDate.ge("2014-12-30")
    ].copy()
    return current, historical


def adjusted_prices():
    paths = json.loads((DATA / "adjusted_manifest.json").read_text())
    prices = pd.concat([
        pd.read_parquet(DATA / "adjusted" / path, columns=["ticker", "date", "adjusted_close"])
        for path in paths
    ], ignore_index=True).rename(columns={"ticker": "Code", "date": "Date", "adjusted_close": "adj_close"})
    prices = prices[prices.Date.between("2014-12-30", "2024-12-30") & prices.adj_close.gt(0)]
    conflicts = prices[prices.duplicated(["Code", "Date"], keep=False)]
    if not conflicts.empty and conflicts.groupby(["Code", "Date"]).adj_close.nunique().gt(1).any():
        raise ValueError("Conflicting adjusted prices")
    prices = prices.drop_duplicates(["Code", "Date"])
    prices["total_return_index"] = np.nan
    prices["source"] = f"{PRICE_BASE}/{PREFIX}"
    return prices


def ownership():
    fields = ["rcept_no", "corp_cls", "stockCode", "corp_name", "stlm_dt", "stock_knd",
              "nm", "trmend_posesn_stock_qota_rt"]
    rows = pd.read_parquet(DATA / "majorHolder.parquet", columns=fields)
    kind = rows.stock_knd.str.replace(r"\s+", "", regex=True)
    rows = rows[rows.corp_cls.isin(["Y", "K"]) & rows.rcept_no.notna() & rows.stlm_dt.notna()]
    latest = rows.groupby("stockCode").stlm_dt.transform("max")
    rows = rows[rows.stlm_dt.eq(latest)]
    rows = rows[rows.rcept_no.eq(rows.groupby("stockCode").rcept_no.transform("max"))].copy()
    kind = kind.loc[rows.index]
    rows = rows[rows.nm.str.strip().str.replace(" ", "").eq("계") &
                kind.isin(["보통주", "보통주식", "의결권있는보통주", "의결권있는주식(보통주)"])].copy()
    rows["disclosed_controller"] = pd.to_numeric(
        rows.trmend_posesn_stock_qota_rt.str.replace(",", ""), errors="coerce") / 100
    rows = rows[rows.disclosed_controller.between(0, 1)].drop_duplicates(
        ["stockCode", "rcept_no", "disclosed_controller"])
    rows = rows[~rows.stockCode.duplicated(keep=False)].rename(
        columns={"stockCode": "Code", "corp_name": "ownership_name", "stlm_dt": "ownership_as_of"})
    rows["ownership_source"] = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + rows.rcept_no
    return rows[["Code", "ownership_name", "ownership_as_of", "disclosed_controller", "ownership_source"]]


def normalize_name(values):
    return (values.astype("string").str.upper()
            .str.replace(r"주식회사|\(주\)|㈜|\s+", "", regex=True))


def sk_members(current):
    frame = pd.read_excel(DATA / Path(FTC).name, sheet_name="소속회사별 내부지분율 현황",
                          header=None, usecols=[1, 2], skiprows=8, names=["group", "name"])
    names = (normalize_name(frame.loc[frame.group.eq("에스케이"), "name"])
             .str.replace(r"^에스케이", "SK", regex=True))
    # Exact normalized legal/display name matches are evidence at the 2025 source date.
    return current.loc[normalize_name(current.Name).isin(names), "Code"]


def dividend_history():
    fields = ["se", "stock_knd", "thstrm", "stlm_dt", "stockCode", "corp_name",
              "quarter", "year", "rcept_no", "corp_cls"]
    frame = pd.read_parquet(DATA / "dividend.parquet", columns=fields)
    metric = frame.se.str.replace(r"\s+", "", regex=True)
    kind = frame.stock_knd.str.replace(r"\s+", "", regex=True)
    mapping = {"(연결)현금배당성향(%)": "reported_payout_pct", "(연결)주당순이익(원)": "reported_eps",
               "주당현금배당금(원)": "reported_dps"}
    frame["metric"] = metric.map(mapping)
    frame = frame[frame.corp_cls.isin(["Y", "K"]) & frame.quarter.eq("4분기") &
                  frame.metric.notna() & frame.rcept_no.notna() & frame.stlm_dt.notna() &
                  (~frame.metric.eq("reported_dps") | kind.isin(["보통주", "보통주식"]))]
    frame = frame[frame.rcept_no.eq(frame.groupby(["stockCode", "year"]).rcept_no.transform("max"))].copy()
    frame["value"] = pd.to_numeric(frame.thstrm.str.replace(",", ""), errors="coerce")
    keys = ["stockCode", "corp_name", "year", "stlm_dt", "rcept_no", "metric"]
    frame = frame.dropna(subset=["value"]).drop_duplicates([*keys, "value"])
    frame = frame[~frame.duplicated(keys, keep=False)]
    result = frame.pivot(index=keys[:-1], columns="metric", values="value").reset_index()
    result["source"] = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo=" + result.rcept_no
    return result.rename(columns={"stockCode": "Code"})


def etf_snapshot():
    raw = pd.read_csv(DATA / "etf_pdf_valid392.csv", dtype={"etf_ticker": str, "stock_ticker": str})
    catalog = pd.read_csv(DATA / "etf_master.csv", dtype={"ticker": str})
    current = raw[raw.base_date.eq(raw.groupby("etf_ticker").base_date.transform("max"))].copy()
    current = current.merge(catalog[["ticker", "name"]], left_on="etf_ticker", right_on="ticker",
                            how="left", validate="m:1")
    current["fund"] = current.name.fillna(current.etf_ticker)
    current["weight"] /= 100
    current["complete"] = (
        current.groupby("etf_ticker").weight.transform("sum").between(.995, 1.005)
        & current.groupby("etf_ticker").weight.transform("count").eq(
            current.groupby("etf_ticker").weight.transform("size"))
    ).astype(int)
    current["source"] = f"{ETF_BASE}/etf_pdf_valid392.csv"
    current = current.rename(columns={"stock_ticker": "Code", "base_date": "as_of"})
    current.loc[current.stock_name.eq("원화현금"), "Code"] = "CASH_KRW"
    columns = ["fund", "as_of", "Code", "weight", "complete", "source", "etf_ticker", "stock_name"]
    return pd.concat([current[columns], physical_ai_changes()[columns]], ignore_index=True)


def physical_ai_changes():
    source = (DATA / "etf-changes.html").read_text()
    fund = "WON 피지컬AI TOP2플러스액티브"
    section = source.split(f'<section class="etf-card" data-search="{fund} 0226G0 ', 1)[1].split("</section>", 1)[0]
    date = re.search(r"(\d{4}-\d{2}-\d{2}) 기준", source)[1]
    records = []
    for row in re.findall(r"<tr(?: [^>]*)?>(.*?)</tr>", section, re.S):
        cells = [unescape(value.strip()) for value in re.findall(r"<td(?: [^>]*)?>(.*?)</td>", row)]
        if len(cells) != 7 or not re.fullmatch(r"[0-9A-Z]{6}", cells[2]):
            continue
        weight = float(cells[4].rstrip("%")) / 100
        if weight > 0:
            code = "CASH_KRW" if cells[1] == "원화예금" else cells[2]
            records.append(dict(fund=fund, as_of=date, Code=code, weight=weight, complete=0,
                                source=ETF_CHANGES, etf_ticker="0226G0", stock_name=cells[1]))
    if not records:
        raise ValueError("Physical AI holdings change snapshot has no rows")
    return pd.DataFrame(records)
