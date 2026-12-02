"""Produce an audited price inventory, eligibility decisions, and ETF overlap."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from html import escape

import numpy as np
import pandas as pd

from collect import BASE, YEARS
from mirror_inputs import adjusted_prices, catalog, dividend_history, etf_snapshot, normalize_name, ownership, sk_members
from collect_mirrors import CATALOG, CATALOG_DATE, DART_BASE, ETF_BASE, ETF_CHANGES, FTC, PRICE_BASE

DATA = Path("data")
INPUT = Path("inputs")
OUTPUT = Path("results")
CORE = ["Code", "Date", "Name", "Market", "Close", "Stocks", "Volume"]
PREFERENCES = {
    "CAGR ≥8%": ("cagr_2024", 0.08, "ge"),
    "상승 ≥7년": ("up_years", 7, "ge"),
    "MDD ≤30%": ("mdd", -0.30, "ge"),
    "회복 ≤2년": ("recovery_years", 2, "le"),
    "유동주식 ≥50%": ("free_float", 0.50, "ge"),
    "최대주주 <33.3%": ("controller", 0.333, "lt"),
}
PORTFOLIO = [
    "WON 초대형IB&금융지주",
    "KODEX AI전력핵심설비",
    "WON 피지컬AI TOP2플러스액티브",
]
QUALITATIVE = [
    "shareholder_policy", "capital_allocation", "buybacks_cancellations",
    "spin_offs_minority_treatment", "competitive_advantage", "organic_growth",
]
FINANCIAL = [
    "eps_growth", "operating_profit_growth", "roe", "roic",
    "free_cash_flow", "stock_count_change", "payout_ratio", "dividend_growth",
]


def optional(filename, columns):
    path = INPUT / filename
    if not path.exists():
        return pd.DataFrame(columns=columns)
    frame = pd.read_csv(path, dtype={"Code": str})
    missing = set(columns) - set(frame)
    if missing:
        raise ValueError(f"{path}: missing {sorted(missing)}")
    return frame


def drawdown(close):
    """Measure close-to-close peak-to-recovery episodes, including censoring."""
    peaks = close.cummax()
    highs = np.flatnonzero(close.eq(peaks).to_numpy())
    previous, recovered = highs[:-1], highs[1:]
    recovered_after_dip = recovered - previous > 1
    days = (close.index[recovered[recovered_after_dip]]
            - close.index[previous[recovered_after_dip]]).days
    longest = int(days.max()) if len(days) else 0
    unfinished = bool(highs[-1] != len(close) - 1)
    open_days = (close.index[-1] - close.index[highs[-1]]).days if unfinished else 0
    return float((close / peaks - 1).min()), longest, unfinished, open_days


def performance(close, anchors, calendar):
    close = close.dropna().sort_index()
    close = close[close.gt(0)]
    if close.empty:
        return {}
    year_end = close.reindex(anchors)
    result = {
        "first_price_date": close.index[0], "last_price_date": close.index[-1],
        "daily_count": len(close), "missing_market_sessions": len(calendar.difference(close.index)),
    }
    for year in (2023, 2024):
        start, end = year_end.iloc[0], year_end.loc[anchors[year - 2014]]
        result[f"cagr_{year}"] = (end / start) ** (1 / (year - 2014)) - 1
    annual = year_end.pct_change(fill_method=None).iloc[1:]
    result.update({f"return_{year}": value for year, value in zip(range(2015, 2025), annual)})
    result["up_years"] = int(annual.gt(0).sum()) if annual.notna().all() else np.nan
    result["up_years_2023"] = int(annual.iloc[:-1].gt(0).sum()) if annual.iloc[:-1].notna().all() else np.nan
    before_policy = close[close.index <= anchors[-2]]
    if not before_policy.empty:
        mdd_2023, recovered_2023, open_2023, open_days_2023 = drawdown(before_policy)
        result.update(mdd_2023=mdd_2023, longest_recovered_days_2023=recovered_2023,
                      unrecovered_2023=open_2023, unrecovered_days_2023=open_days_2023)
    mdd, recovered, unfinished, open_days = drawdown(close)
    result.update(mdd=mdd, longest_recovered_days=recovered,
                  unrecovered=unfinished, unrecovered_days=open_days,
                  recovery_years=np.nan if unfinished else recovered / 365.2425)
    if recovered / 365.2425 > 2 or open_days / 365.2425 > 2:
        result["recovery_years"] = max(recovered, open_days) / 365.2425
    return result


def svg_chart(code, label, series, adjusted, end_date="2024-12-31"):
    """Plot every available daily observation on one shared calendar axis."""
    series = series.dropna()
    series = series[series.gt(0)]
    if series.empty:
        return None
    start = pd.Timestamp("2014-12-30")
    end = pd.Timestamp(end_date)
    low, high = series.min(), series.max()
    span = high - low or 1
    x = 100 + (series.index - start).days * 860 / (end - start).days
    y = 335 - (series.to_numpy() - low) * 270 / span
    points = " ".join(f"{a:.1f},{b:.1f}" for a, b in zip(x, y))
    subtitle = "수정종가" if adjusted else "비수정 종가 · 기업행사에 따른 단절 포함"
    grid = []
    for year in range(2015, end.year + 1):
        tick = 100 + (pd.Timestamp(f"{year}-01-01") - start).days * 860 / (end - start).days
        grid.append(f'<path d="M{tick:.1f},65V335" stroke="#e2e8f0"/>')
        grid.append(f'<text x="{tick:.1f}" y="360">{year}</text>')
    for fraction in np.linspace(0, 1, 5):
        tick = 335 - fraction * 270
        grid.append(f'<path d="M100,{tick:.1f}H960" stroke="#e2e8f0"/>')
        grid.append(f'<text x="12" y="{tick + 5:.1f}">{low + fraction * span:,.0f}</text>')
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1000 390" font-family="sans-serif" font-size="12">
<rect width="1000" height="390" fill="white"/>
<text x="18" y="26" font-size="20">{escape(str(label))} ({code})</text>
<text x="18" y="47">{subtitle} | 원 | {series.index[0].date()}~{series.index[-1].date()}</text>
{''.join(grid)}
<polyline points="{points}" fill="none" stroke="#176592" stroke-width="1.5"/>
</svg>"""


def gate(row):
    failures, unknown = [], []
    for column, valid, reason in (
        ("security_type", "common", "보통주 아님"),
        ("domicile", "KR", "국내 기업 아님"),
        ("group_is_sk", 0, "SK 계열"),
        ("suspended", 0, "거래정지"),
        ("delisting_process", 0, "상장폐지 절차"),
    ):
        value = row[column]
        if pd.isna(value):
            unknown.append(column)
        elif value != valid:
            failures.append(reason)
    if pd.isna(row["controller"]):
        unknown.append("controller")
    elif row["controller"] >= 0.5:
        failures.append("최대주주 및 특수관계인 ≥50%")
    if pd.notna(row["DelistingDate"]) and not row["currently_observed"]:
        failures.append("상장폐지 " + str(row["DelistingDate"]) + " " + str(row["Reason"]))
    elif not row["currently_observed"]:
        unknown.append("최신 상장 확인")
    return " | ".join(failures), " | ".join(unknown)


def summarize_financials(annual):
    if annual.duplicated(["Code", "year"]).any():
        raise ValueError("Duplicate financial code/year pairs")
    entries = []
    for code, group in annual.sort_values("year").groupby("Code"):
        end = group.iloc[-1]
        base = group[group.year.eq(end.year - 10)]
        metrics = {
            "Code": code, "financial_as_of": end.as_of,
            "financial_source": " | ".join(sorted(group.source.dropna().unique())),
            "financial_year": end.year,
            "roe": end.roe, "roic": end.roic, "payout_ratio": end.payout_ratio,
            "free_cash_flow": end.operating_cash_flow - end.capital_expenditure,
        }
        if not base.empty:
            base = base.iloc[0]
            for field, metric in [
                ("eps", "eps_growth"), ("operating_profit", "operating_profit_growth"),
                ("dps", "dividend_growth"), ("issued_shares", "stock_count_change"),
            ]:
                start, finish = base[field], end[field]
                if start > 0 and finish >= 0:
                    ratio = finish / start
                    metrics[metric] = ratio - 1 if field == "issued_shares" else ratio ** 0.1 - 1
        entries.append(metrics)
    return pd.DataFrame(entries).reindex(columns=["Code", *FINANCIAL, "financial_year",
                                                   "financial_as_of", "financial_source"])


def overlap(funds, universe, candidates):
    matches = funds.merge(universe[["Code", "Name", "industry"]], on="Code", how="left")
    matches["기존 ETF"] = matches.fund.isin(PORTFOLIO)
    matches["최종 후보"] = matches.Code.isin(candidates.Code)
    matches["종목 중복"] = np.where(matches["최종 후보"] & matches["기존 ETF"], "중복", "")
    summary = []
    for fund in PORTFOLIO:
        rows = matches[matches.fund.eq(fund)]
        for date, holdings in rows.groupby("as_of"):
            complete = holdings.complete.eq(1).all() and holdings.weight.notna().all()
            can_compare = not candidates.empty
            exact = holdings[holdings["최종 후보"]]
            sector = holdings[holdings.industry.notna() & holdings.industry.isin(candidates.industry.dropna())]
            summary.append({
                "ETF": fund, "기준일": date, "자료상태": "전체 확인" if complete else "일부 편입만 확인",
                "편입 행": len(holdings),
                "종목중복 비중": exact.weight.sum() if complete and can_compare else np.nan,
                "산업중복 확인 비중": sector.weight.sum() if complete and can_compare else np.nan,
                "중복 판정": "비교 가능" if can_compare else "후보 미산출",
                "산업 미분류 비중": holdings.loc[holdings.industry.isna(), "weight"].sum(min_count=1),
            })
        if rows.empty:
            summary.append({"ETF": fund, "자료상태": "전체 편입자료 미확보"})
    return matches, pd.DataFrame(summary)


def main():
    charts_dir = OUTPUT / "charts"
    workbook_dir = OUTPUT / "workbooks"
    for directory in (charts_dir, workbook_dir):
        directory.mkdir(parents=True, exist_ok=True)
    history = pd.concat([pd.read_parquet(DATA / f"marcap-{year}.parquet", columns=CORE)
                         for year in YEARS], ignore_index=True)
    history["Market"] = history.Market.replace("KOSDAQ GLOBAL", "KOSDAQ")
    history = history[history.Market.isin(["KOSPI", "KOSDAQ"])]
    if history.duplicated(["Code", "Date"]).any():
        raise ValueError("Duplicate historical code/date pairs")
    snapshots = history.groupby(history.Date.dt.year).Date.max()
    dates = history.Date.drop_duplicates().sort_values()
    calendar = pd.DatetimeIndex(dates[dates.ge(snapshots[2014])])
    history = history[history.Date.ge(snapshots[2014])].sort_values("Date")
    current, delistings = catalog()
    current = current.set_index("Code")
    current_date = CATALOG_DATE
    sk_codes = set(sk_members(current.reset_index()))
    delisted = delistings.sort_values("DelistingDate").drop_duplicates("Code", keep="last").set_index("Code")
    company = optional("companies.csv", ["Code", "security_type", "domicile", "group_is_sk",
                                        "suspended", "delisting_process", "controller",
                                        "free_float", "industry", "as_of", "source"])
    annual_financials = optional(
        "annual_financials.csv",
        ["Code", "year", "eps", "operating_profit", "roe", "roic", "operating_cash_flow",
         "capital_expenditure", "issued_shares", "payout_ratio", "dps", "as_of", "source"],
    )
    financial = summarize_financials(annual_financials)
    review = optional("review.csv", ["Code", *QUALITATIVE, "review_score", "review_as_of", "review_source"])
    official_prices = optional("prices.csv", ["Code", "Date", "adj_close", "total_return_index", "source"])
    if official_prices.empty:
        official_prices = adjusted_prices()
    for frame, column in [(company, "controller"), (company, "free_float"),
                          (review, "review_score")]:
        values = pd.to_numeric(frame[column], errors="raise")
        if not values.dropna().between(0, 1).all():
            raise ValueError(f"{column}: use fractions in [0, 1]")
        frame[column] = values
    official_prices["Date"] = pd.to_datetime(official_prices.Date)
    official_prices = official_prices[official_prices.Date.between(calendar[0], calendar[-1])]
    if official_prices.duplicated(["Code", "Date"]).any():
        raise ValueError("Duplicate adjusted code/date pairs")
    verified_groups = dict(tuple(official_prices.groupby("Code")))
    history_groups = dict(tuple(history.groupby("Code")))
    all_codes = sorted(set(history_groups) | set(current.index) | set(company.Code) | set(delisted.index))
    records = []
    chart_links = []
    with ZipFile(charts_dir / "기업별_주가그래프.zip", "w", ZIP_DEFLATED) as charts:
        for code in all_codes:
            block = history_groups.get(code)
            verified = verified_groups.get(code)
            entry = {"Code": code, "currently_observed": code in current.index}
            if block is not None:
                entry.update(Name=block.Name.iloc[-1], Market=block.Market.iloc[-1],
                             first_observed=block.Date.iloc[0], last_observed=block.Date.iloc[-1])
                raw = block.set_index("Date").Close
                stats = performance(raw, snapshots.tolist(), calendar)
                entry.update({f"raw_{key}": value for key, value in stats.items()})
                counts = block.set_index("Date").Stocks.reindex([snapshots[2014], snapshots[2024]])
                entry["raw_listed_shares_change"] = counts.iloc[1] / counts.iloc[0] - 1
                entry["raw_zero_volume_days"] = int(block.Volume.eq(0).sum())
            if code in delisted.index:
                previous = delisted.loc[code]
                entry.setdefault("Name", previous.Name)
                entry.setdefault("Market", previous.Market)
                entry.update(DelistingDate=previous.DelistingDate, Reason=previous.Reason,
                             historical_security_type=previous.Kind)
            if code in current.index:
                live = current.loc[code]
                entry.update(Name=live.Name, Market=live.Market, mirror_industry=live.Industry,
                             mirror_listing_date=live.ListingDate, mirror_dept=live.Dept,
                             mirror_region=live.Region)
            if verified is not None:
                adjusted = verified.set_index("Date").adj_close.sort_index()
                stats = performance(adjusted, snapshots.tolist(), calendar)
                entry.update(stats)
                sources = sorted(verified.source.dropna().unique())
                entry["price_source"] = " | ".join(sources) if len(sources) and verified.source.notna().all() else None
                total = verified.set_index("Date").total_return_index.reindex(snapshots.tolist())
                if total.iloc[0] > 0 and total.iloc[-1] > 0:
                    entry["total_return_2024"] = total.iloc[-1] / total.iloc[0] - 1
                if total.iloc[0] > 0 and total.iloc[-2] > 0:
                    entry["total_return_2023"] = total.iloc[-2] / total.iloc[0] - 1
            series = adjusted if verified is not None else raw if block is not None else None
            if series is not None:
                chart = svg_chart(code, entry.get("Name", code), series, verified is not None)
                if chart:
                    charts.writestr(f"{code}.svg", chart)
                    label = escape(str(entry.get("Name", code)))
                    chart_links.append(f'<li><a href="{code}.svg">{code} {label}</a></li>')
            records.append(entry)
        charts.writestr("index.html", """<!doctype html><html lang="ko"><meta charset="utf-8">
<title>기업별 주가 그래프</title><h1>2014년 말~2024년 말 기업별 일별 종가</h1>
<p>브라우저의 페이지 검색으로 종목명이나 코드를 찾을 수 있습니다.</p><ul>"""
                        + "".join(chart_links) + "</ul></html>")
    company_info = pd.DataFrame(records)
    for supplemental in [company, financial, review]:
        company_info = company_info.merge(supplemental, on="Code", how="left", validate="1:1")
    company_info = company_info.merge(ownership(), on="Code", how="left", validate="1:1")
    names_match = normalize_name(company_info.Name).eq(normalize_name(company_info.ownership_name)).fillna(False)
    company_info.loc[~names_match, ["disclosed_controller", "ownership_as_of", "ownership_source"]] = None
    company_info["industry"] = company_info.industry.fillna(company_info.mirror_industry)
    spac = company_info.mirror_dept.eq("SPAC(소속부없음)")
    foreign = company_info.mirror_dept.eq("외국기업(소속부없음)")
    company_info.loc[spac, "security_type"] = "spac"
    company_info.loc[foreign, "domicile"] = "non-KR"
    company_info["2025 FTC SK 명단 일치"] = company_info.Code.isin(sk_codes)
    company_info.loc[company_info["2025 FTC SK 명단 일치"] & company_info.group_is_sk.isna(), "group_is_sk"] = 1
    company_info["기준일 공시 최대주주 ≥50%"] = np.select(
        [company_info.disclosed_controller.isna(), company_info.disclosed_controller.ge(.5)],
        ["미확인", "50% 이상"], default="50% 미만")
    market_fields = ["cagr_2024", "cagr_2023", "up_years", "up_years_2023",
                     "mdd", "recovery_years", "longest_recovered_days", "unrecovered",
                     "unrecovered_days", "total_return_2024", "total_return_2023",
                     "missing_market_sessions", "price_source"]
    for field in market_fields:
        if field not in company_info:
            company_info[field] = np.nan
    reasons = company_info.apply(gate, axis=1, result_type="expand")
    company_info[["제외 사유", "미확인 필수 조건"]] = reasons
    market_required = ["cagr_2024", "cagr_2023", "up_years", "mdd",
                       "longest_recovered_days", "total_return_2024", "total_return_2023", "price_source"]
    required = [*market_required, *FINANCIAL, *QUALITATIVE, "review_score", "industry", "free_float",
                "as_of", "source", "review_as_of", "review_source", "financial_as_of", "financial_source"]
    missing = company_info[required].isna()
    company_info["10년 원시 시세 기간"] = np.where(
        company_info.raw_cagr_2024.notna(), "양 끝 연말 확보",
        np.where(company_info.first_observed.isna(), "기간 내 미관측",
                 "연말 시점 결측 또는 짧은 관측 기간"))
    company_info["미확보 평가 항목"] = missing.apply(lambda row: " | ".join(row.index[row]), axis=1)
    company_info["분석 상태"] = np.select(
        [company_info["제외 사유"].ne(""),
         company_info["미확인 필수 조건"].eq("") & ~missing.any(axis=1)
         & company_info.missing_market_sessions.eq(0)],
        ["제외", "분석 성공"], default="분석 실패·미확인")
    for label, (field, limit, op) in PREFERENCES.items():
        values = company_info[field]
        condition = getattr(values.round(12), op)(limit)
        company_info[label] = np.select([values.isna(), condition], ["미확인", "통과"], default="탈락")
    qualified = company_info[company_info["분석 상태"].eq("분석 성공")].copy()
    qualified["우대 충족 수"] = qualified[list(PREFERENCES)].eq("통과").sum(axis=1)
    qualified["종합 점수"] = (
        qualified["우대 충족 수"] / len(PREFERENCES) * 30
        + qualified[["cagr_2024", "cagr_2023", "mdd", "total_return_2024"]].rank(pct=True).mean(axis=1) * 25
        + qualified[["eps_growth", "operating_profit_growth", "roe", "roic"]].rank(pct=True).mean(axis=1) * 25
        + qualified["review_score"] * 20
    )
    top50 = qualified.sort_values(["종합 점수", "Code"], ascending=[False, True]).head(50)
    top20 = top50.head(20)
    funds = optional("etfs.csv", ["fund", "as_of", "Code", "weight", "complete", "source"])
    if funds.empty:
        funds = etf_snapshot()
    if not np.isfinite(pd.to_numeric(funds.weight.dropna())).all():
        raise ValueError("ETF weights must be finite decimal fractions")
    holdings, overlaps = overlap(funds, company_info, top20)
    portfolio_holdings = holdings[holdings["기존 ETF"]].copy()
    portfolio_holdings["산업 확인"] = portfolio_holdings.industry.fillna("미분류")
    portfolio_holdings.loc[portfolio_holdings.Code.eq("CASH_KRW"), "산업 확인"] = "현금"
    sector_weights = (portfolio_holdings.groupby(["fund", "as_of", "산업 확인"], as_index=False)
                      .weight.sum(min_count=1))
    pairs = []
    for i, fund in enumerate(PORTFOLIO):
        for other in PORTFOLIO[i + 1:]:
            left, right = [portfolio_holdings[portfolio_holdings.fund.eq(name)]
                           for name in (fund, other)]
            pairs.append({"ETF A": fund, "ETF B": other, "A 기준일": left.as_of.max(),
                          "B 기준일": right.as_of.max(), "공통 직접 종목코드": None,
                          "공통 확인 산업": None, "자료 범위": "동시점 전체 비교 미확인",
                          "서로 다른 스냅샷 공통 종목": None})
            if not left.empty and not right.empty:
                common = sorted((set(left.Code) & set(right.Code)) - {"CASH_KRW"})
                pairs[-1]["서로 다른 스냅샷 공통 종목"] = ", ".join(common) if common else "관측 없음"
            if (not left.empty and not right.empty and left.complete.eq(1).all()
                and right.complete.eq(1).all() and left.as_of.max() == right.as_of.max()):
                a, b = [x[x.as_of.eq(x.as_of.max()) & ~x.Code.eq("CASH_KRW")] for x in (left, right)]
                direct = sorted(set(a.Code) & set(b.Code))
                sectors = sorted(set(a.industry.dropna()) & set(b.industry.dropna()))
                pairs[-1]["자료 범위"] = "동시점 전체 자료"
                pairs[-1]["공통 직접 종목코드"] = ", ".join(direct) if direct else "없음"
                pairs[-1]["공통 확인 산업"] = ", ".join(sectors) if sectors else "없음"
    dividends = dividend_history()
    company_dividends = dividends.merge(company_info[["Code", "Name"]], on="Code", how="inner")
    company_dividends = company_dividends[
        normalize_name(company_dividends.corp_name).eq(normalize_name(company_dividends.Name))]
    latest_dividends = (company_dividends.sort_values("year").drop_duplicates("Code", keep="last")
                        .drop(columns=["corp_name", "Name", "source"])
                        .rename(columns={"year": "dividend_report_year", "stlm_dt": "dividend_report_as_of"}))
    company_info = company_info.merge(latest_dividends, on="Code", how="left", validate="1:1")
    condition_rows = company_info[["Code", "Name", *PREFERENCES]].melt(
        id_vars=["Code", "Name"], var_name="우대 조건", value_name="판정")
    observed_2024 = int(company_info.last_observed.eq(snapshots[2024]).sum())
    summary = {
        "종목·폐지 미러 기준일": current_date,
        "시세 분석 시작": str(calendar[0].date()), "시세 분석 끝": str(calendar[-1].date()),
        "원천 관측 및 추가 검증 코드 합집합": len(company_info),
        "기간 관측 코드": len(history_groups), "2024년 말 코드": observed_2024,
        "최신 스냅샷 코드": len(current), "최신 스냅샷 미관측 코드": int((~company_info.currently_observed).sum()),
        "전체 적격 보통주 모집단": "미확정",
        "폐지 원장 행": len(delistings),
        "수정시세 코드": len(verified_groups),
        "수정시세 10년 양끝 코드": int(company_info.cagr_2024.notna().sum()),
        "시세 네 조건 모두 충족": int(company_info[list(PREFERENCES)[:4]].eq("통과").all(axis=1).sum()),
        "공시 지분율 확보 코드": int(company_info.disclosed_controller.notna().sum()),
        "공시 기준일 지분율 50% 이상 코드": int(company_info.disclosed_controller.ge(.5).sum()),
        "공시 EPS·배당 보조 기록 코드": company_dividends.Code.nunique(),
        "원시 시세 행": len(history), "원시 시세 양끝 확보 코드": int(company_info.raw_cagr_2024.notna().sum()),
        "분석 성공": len(qualified), "분석 실패·미확인": int(company_info["분석 상태"].eq("분석 실패·미확인").sum()),
        "제외": int(company_info["분석 상태"].eq("제외").sum()), "상위 50 산출": len(top50),
        "우선 20 산출": len(top20),
    }
    sources = {
        "KRX 원시 시세 미러 (2014~2024)": BASE,
        "최신 종목 및 상장폐지 미러": f"{CATALOG} ({CATALOG_DATE}, 최신 가격 미사용)",
        "수정주가 미러": PRICE_BASE,
        "공시 최대주주 지분 원천 미러": f"{DART_BASE}/majorHolder.parquet",
        "공시 EPS 및 배당 원천 미러": f"{DART_BASE}/dividend.parquet",
        "2025년 FTC 계열 대조 원장": FTC,
        "역사적 ETF 편입": f"{ETF_BASE}/etf_pdf_valid392.csv",
        "피지컬AI ETF 편입 변동분": ETF_CHANGES,
        "공식 종목 분류·정지·폐지 확인 필요": "https://kind.krx.co.kr",
        "공식 주가·상품 정보 확인 필요": "https://data.krx.co.kr",
        "재무·지분·주주 정책 확인 필요": "https://opendart.fss.or.kr",
        "SK 계열 확인 필요": "https://egroup.go.kr",
        "ETF 전체 편입 확인 필요": "https://www.samsungfund.com / https://www.woorifund.com / https://www.funetf.co.kr",
        "raw_ 열": "비수정 종가 기반 참고치. 수정주가 검증과 우대 판정에 사용하지 않음.",
    }
    sheets = {
        "조사 집계": pd.Series(summary, name="값").rename_axis("항목").reset_index(),
        "전체 관측 목록": company_info, "상장폐지 원장": delistings,
        "기존 ETF 편입": portfolio_holdings,
        "기존 ETF 산업 비중": sector_weights,
        "기존 ETF 상호 중복": pd.DataFrame(pairs),
        "공시 EPS 및 배당 참고": company_dividends,
        "연도별 재무 원장": annual_financials, "조건 통과": condition_rows[condition_rows.판정.eq("통과")],
        "조건 탈락": condition_rows[condition_rows.판정.eq("탈락")],
        "조건 미확인": condition_rows[condition_rows.판정.eq("미확인")],
        "필수 제외 및 미확인": company_info[["Code", "Name", "분석 상태", "제외 사유", "미확인 필수 조건", "미확보 평가 항목"]],
        "종합 상위 50": top50, "우선 검토 20": top20,
        "ETF 전체 편입 원장": holdings, "후보 편입 ETF": holdings[holdings["최종 후보"]],
        "기존 ETF 중복": overlaps,
        "출처": pd.Series(sources, name="출처·설명").rename_axis("데이터").reset_index(),
    }
    with pd.ExcelWriter(workbook_dir / "국내상장기업_장기복리_조사.xlsx", engine="openpyxl") as excel:
        for name, frame in sheets.items():
            frame.to_excel(excel, sheet_name=name, index=False, freeze_panes=(1, 2))
            sheet = excel.sheets[name]
            sheet.auto_filter.ref = sheet.dimensions
    print(pd.Series(summary).to_string())


if __name__ == "__main__":
    main()
