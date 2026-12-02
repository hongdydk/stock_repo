"""Generate the research dashboard and auditable ETF tables from pinned inputs."""
from html import escape
from pathlib import Path
from string import Template

import pandas as pd

from collect_mirrors import ETF_BASE, ETF_CHANGES
from mirror_inputs import physical_ai_changes

DOCS = Path("docs")
DOC_DATA = DOCS / "data"
TEMPLATE = Path(__file__).resolve().parent / "templates" / "report.template.html"
DATE = "2026-04-30"
REPORT = Path("results/workbooks/국내상장기업_2025상반기_보완.xlsx")


def table(headers, rows, identifier=""):
    heading = "".join(f'<th scope="col">{escape(str(head))}</th>' for head in headers)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="table" tabindex="0"><table id="{identifier}"><thead><tr>{heading}</tr></thead><tbody>{body}</tbody></table></div>'


def write_markdown(path, title, description, frame, float_format=None):
    def cell(value):
        if pd.isna(value):
            return ""
        if float_format and isinstance(value, float):
            value = format(value, float_format)
        return escape(str(value), quote=False).replace("\\", "\\\\").replace("|", r"\|").replace("\n", " ")

    def row(values):
        return "| " + " | ".join(cell(value) for value in values) + " |"

    lines = [f"# {title}", "", description, "", row(frame.columns),
             row(["---"] * len(frame.columns))]
    lines.extend(row(values) for values in frame.itertuples(index=False, name=None))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def pct(value):
    return f"{value:.2f}%"


def bars(items, scale):
    return "".join(
        f'<li><div><span>{escape(name)}</span><strong>{escape(label)}</strong></div>'
        f'<div class="track" aria-hidden="true"><i style="width:{value / scale * 100:.3f}%"></i></div></li>'
        for name, value, label in items
    )


def build():
    DOC_DATA.mkdir(parents=True, exist_ok=True)
    stocks = pd.read_excel(REPORT, sheet_name="전체 관측 목록", dtype={"Code": str})
    complete = stocks["수정주가 전 거래일 확보"].eq(True)
    growth = complete & stocks.cagr_to_june.ge(.08)
    consistent = complete & stocks.up_years.ge(7)
    joint = stocks[growth & consistent]
    cohort = joint[joint["분석 상태"].ne("제외") & joint["기준일 공시 최대주주 ≥50%"].ne("50% 이상")].copy()
    cohort = cohort.sort_values(["cagr_to_june", "Code"], ascending=[False, True])
    cohort_codes = set(cohort.Code)
    ownership_known = set(cohort.loc[cohort["기준일 공시 최대주주 ≥50%"].eq("50% 미만"), "Code"])
    domestic = set(stocks.loc[stocks.currently_observed.eq(True) & stocks.domicile.ne("non-KR"), "Code"])
    columns = ["etf_ticker", "base_date", "stock_ticker", "stock_name", "weight"]
    pdf = pd.read_csv("data/etf_pdf_valid392.csv", usecols=columns,
                      dtype={"etf_ticker": str, "stock_ticker": str})
    pdf = pdf[pdf.base_date.eq(DATE)].copy()
    raw_fund_count = pdf.etf_ticker.nunique()
    catalog = pd.read_csv("data/etf_master.csv", dtype={"ticker": str}).set_index("ticker")
    cash = pdf.stock_name.str.contains("원화(?:현금|예금)", regex=True, na=False)
    pdf.loc[cash, "stock_ticker"] = "CASH_KRW"
    pdf["domestic_weight"] = pdf.weight.where(pdf.stock_ticker.isin(domestic), 0)
    stats = pdf.groupby("etf_ticker").agg(
        total=("weight", "sum"), min_weight=("weight", "min"),
        positions=("stock_ticker", "size"), observed_weights=("weight", "count"),
        domestic_weight=("domestic_weight", "sum"),
    ).join(catalog)
    screened = stats[
        stats.total.between(99.5, 100.5) & stats.min_weight.ge(0)
        & stats.positions.eq(stats.observed_weights) & stats.domestic_weight.ge(80)
        & stats.name.notna() & ~stats.name.str.contains("레버리지|인버스", na=False)
    ].copy()
    weights = (pdf.groupby(["etf_ticker", "stock_ticker"]).weight.sum()
               .unstack(fill_value=0).reindex(screened.index))
    funds = weights.drop(columns=["CASH_KRW"], errors="ignore")
    cohort_weights = funds.reindex(columns=sorted(cohort_codes), fill_value=0)
    screened["cohort_weight"] = cohort_weights.sum(axis=1)
    screened["cohort_count"] = cohort_weights.gt(0).sum(axis=1)
    screened["ownership_checked_weight"] = cohort_weights.reindex(
        columns=sorted(ownership_known), fill_value=0).sum(axis=1)
    portfolio_codes = ["0154F0", "487240"]
    partial_codes = set(physical_ai_changes().Code) - {"CASH_KRW"}
    sectors = stocks.set_index("Code").industry.dropna()
    portfolio_sector_codes = [
        set(funds.loc[ticker][funds.loc[ticker].gt(0)].index) for ticker in portfolio_codes
    ] + [partial_codes]
    for codes, label in zip(portfolio_sector_codes, ["finance", "power", "physical_observed"]):
        classes = set(sectors.reindex(sorted(codes)).dropna())
        matching_codes = sectors[sectors.isin(classes)].index
        screened[f"sector_{label}"] = funds.reindex(columns=matching_codes, fill_value=0).sum(axis=1)
    screened["sector_unclassified"] = funds.loc[:, ~funds.columns.isin(sectors.index)].sum(axis=1)
    for ticker, column in zip(portfolio_codes, ["overlap_finance", "overlap_power"]):
        holdings = funds.loc[ticker]
        shared_codes = holdings[holdings.gt(0)].index
        screened[column] = funds[shared_codes].sum(axis=1)
    screened["overlap_physical_observed"] = funds.reindex(columns=sorted(partial_codes), fill_value=0).sum(axis=1)
    ranked = screened.sort_values(["cohort_weight", "cohort_count", "name"], ascending=[False, False, True])
    breadth = screened.sort_values(["cohort_count", "cohort_weight"], ascending=False)
    lookup = cohort.set_index("Code").Name
    fund_matches = (cohort_weights.stack().rename("weight_pct").reset_index())
    fund_matches = fund_matches[fund_matches.weight_pct.gt(0)]
    fund_matches["stock_name"] = fund_matches.stock_ticker.map(lookup)
    fund_matches["fund_name"] = fund_matches.etf_ticker.map(screened.name)
    write_markdown(DOC_DATA / "etf-holdings-matches.md", "ETF별 참고 종목 편입 내역",
                   f"편입 기준일 {DATE}. 편입 비중은 퍼센트 단위입니다.", fund_matches)
    write_markdown(DOC_DATA / "etf-ranking.md", "국내 ETF 참고 종목 편입 순위",
                   f"편입 기준일 {DATE}. 비중과 중복률은 퍼센트 단위입니다.",
                   ranked.reset_index(), float_format=".4f")
    stock_columns = ["Code", "Name", "industry", "cagr_2023", "cagr_2024", "cagr_to_june",
                     "return_2025_h1", "up_years", "mdd_to_june", "ownership_as_of", "disclosed_controller",
                     "미확인 필수 조건"]
    write_markdown(DOC_DATA / "stock-screen.md", "ETF 비교에 사용한 참고 종목",
                   "주가 기준일 2025-06-30. 수익률·낙폭·지분율은 소수 비율입니다. 빈 칸은 미확인입니다.",
                   cohort[stock_columns])

    def holdings_label(code):
        row = cohort_weights.loc[code]
        return " · ".join(f"{lookup[ticker]} {pct(weight)}"
                          for ticker, weight in row[row.gt(0)].sort_values(ascending=False).items())

    def pick(code, rationale):
        fund = ranked.loc[code]
        return (fund["name"], code, pct(fund.cohort_weight), int(fund.cohort_count), rationale,
                holdings_label(code))

    picks = [
        pick("438740", "편입 수와 비중을 함께 볼 때 우선 비교"),
        pick("463250", "편입 비중 1위. 방산·우주에 집중"),
        pick("325010", "업종 테마보다 넓게 담는 성장주형 비교 대상"),
    ]
    overlap_codes = ["438740", "463250", "325010", "0154F0", "487240"]
    overlap_rows = [
        (row["name"], pct(row.cohort_weight), int(row.cohort_count), pct(row.overlap_finance),
         pct(row.overlap_power), pct(row.overlap_physical_observed))
        for _, row in ranked.loc[overlap_codes].iterrows()
    ]
    sector_rows = [
        (row["name"], pct(row.sector_finance), pct(row.sector_power),
         pct(row.sector_physical_observed), pct(row.sector_unclassified))
        for _, row in ranked.loc[overlap_codes[:3]].iterrows()
    ]
    top_rows = [(code, row["name"], pct(row.cohort_weight), int(row.cohort_count),
                 pct(row.ownership_checked_weight), row.industry)
                for code, row in ranked.head(15).iterrows()]
    cohort_rows = [(row.Code, row.Name, pct(row.cagr_to_june * 100), int(row.up_years),
                    pct(row.mdd_to_june * 100), row["기준일 공시 최대주주 ≥50%"])
                   for _, row in cohort.iterrows()]
    report = Template(TEMPLATE.read_text())
    (DOCS / "index.html").write_text(report.substitute(
        coverage=f"{int(complete.sum()):,}", cohort=len(cohort), known=len(ownership_known),
        unknown=len(cohort) - len(ownership_known), joint=len(joint),
        fund_count=len(ranked), raw_fund_count=raw_fund_count,
        latest=f"{len(stocks):,}",
        price_bars=bars([("CAGR 8% 이상", growth.sum(), f"{growth.sum()}개"),
                         ("10년 중 7년 이상 상승", consistent.sum(), f"{consistent.sum()}개"),
                         ("두 조건 동시 충족", len(joint), f"{len(joint)}개"),
                         ("확인된 제외 근거 반영 후", len(cohort), f"{len(cohort)}개")], growth.sum()),
        weight_bars=bars([(row["name"], row.cohort_weight, pct(row.cohort_weight))
                          for _, row in ranked.head(8).iterrows()], 50),
        breadth_bars=bars([(row["name"], row.cohort_count, f"{row.cohort_count}개")
                           for _, row in breadth.head(8).iterrows()], len(cohort)),
        picks=table(["ETF", "코드", "편입 비중", "종목 수", "선택 이유", "해당 편입 종목"], picks),
        overlap=table(["ETF", "참고군 비중", "종목 수", "WON 금융과 공통", "KODEX 전력과 공통",
                       "WON 피지컬AI 확인분과 공통"], overlap_rows),
        sector_overlap=table(["ETF", "WON 금융과 공통 산업", "KODEX 전력과 공통 산업",
                              "WON 피지컬AI 확인분과 공통 산업", "분류 미확인"], sector_rows),
        ranked=table(["코드", "ETF", "비중", "종목 수", "공시 50% 미만 확인분", "원장 분류"], top_rows),
        stocks=table(["코드", "종목", "CAGR", "상승 연도", "MDD", "공시 최대주주"], cohort_rows, "stock-table"),
        etf_source=ETF_BASE, physical_source=ETF_CHANGES,
    ))
    print(ranked.loc[overlap_codes, ["name", "cohort_weight", "cohort_count", "overlap_finance",
                                    "overlap_power", "overlap_physical_observed"]].to_string())


if __name__ == "__main__":
    build()
