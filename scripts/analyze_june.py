"""Extend the previous survey's price window to June 30, 2025."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
from html import escape
import json

import numpy as np
import pandas as pd

from analyze import drawdown, svg_chart
from collect import BASE
from collect_mirrors import PRICE_BASE

DATA = Path("data")
RESULTS = Path("results")
START = pd.Timestamp("2014-12-30")
OLD_END = pd.Timestamp("2024-12-30")
END = pd.Timestamp("2025-06-30")


def market_data(year):
    data = pd.read_parquet(DATA / f"marcap-{year}.parquet", columns=["Code", "Date", "Name", "Market", "Close"])
    return data[data.Market.isin(["KOSPI", "KOSDAQ", "KOSDAQ GLOBAL"]) & data.Date.between(START, END)]


def adjusted_data():
    paths = []
    for name in ("adjusted_manifest.json", "june_manifest.json"):
        paths.extend(json.loads((DATA / name).read_text()))
    frame = pd.concat([pd.read_parquet(DATA / "adjusted" / path,
                                      columns=["ticker", "date", "adjusted_close"])
                       for path in paths], ignore_index=True)
    frame = frame[frame.date.between(START, END) & frame.adjusted_close.gt(0)]
    duplicates = frame[frame.duplicated(["ticker", "date"], keep=False)]
    if not duplicates.empty and duplicates.groupby(["ticker", "date"]).adjusted_close.nunique().gt(1).any():
        raise ValueError("Conflicting adjusted prices")
    return frame.drop_duplicates(["ticker", "date"]).sort_values("date")


def metrics(series, calendar):
    series = series[series.gt(0)].dropna()
    if series.empty:
        return {}
    initial, december, june = series.reindex([START, OLD_END, END])
    mdd, longest, unfinished, open_days = drawdown(series)
    recovery_pass = np.nan if unfinished else longest <= 2 * 365.2425
    if max(longest, open_days) > 2 * 365.2425:
        recovery_pass = False
    return {
        "first_observation": series.index[0],
        "last_observation": series.index[-1],
        "cagr_to_june": (june / initial) ** (365.2425 / (END - START).days) - 1,
        "return_2025_h1": june / december - 1,
        "mdd_to_june": mdd,
        "longest_completed_recovery_days": longest,
        "unrecovered_at_cutoff": unfinished,
        "unrecovered_days": open_days,
        "missing_market_sessions": len(calendar.difference(series.index)),
        "recovery_within_two_years": recovery_pass,
    }


def main():
    workbook_dir = RESULTS / "workbooks"
    charts_dir = RESULTS / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    prior_path = workbook_dir / "국내상장기업_장기복리_조사.xlsx"
    prior = pd.read_excel(prior_path, sheet_name="전체 관측 목록", dtype={"Code": str})
    raw = pd.concat([market_data(year) for year in range(2014, 2026)], ignore_index=True).sort_values("Date")
    calendar = pd.DatetimeIndex(raw.Date.drop_duplicates())
    if calendar[0] != START or calendar[-1] != END or raw.duplicated(["Code", "Date"]).any():
        raise ValueError("Unexpected calendar coverage or duplicate prices")
    labels = raw.drop_duplicates("Code", keep="last").set_index("Code").Name
    raw_groups = {code: group.set_index("Date").Close for code, group in raw.groupby("Code")}
    adjusted_groups = {code: group.set_index("date").adjusted_close
                       for code, group in adjusted_data().groupby("ticker")}
    records, index = [], []
    codes = sorted(set(prior.Code) | set(raw_groups))
    with ZipFile(charts_dir / "2025상반기_주가그래프.zip", "w", ZIP_DEFLATED) as charts:
        for code in codes:
            entry = {"Code": code, "name_in_price_series": labels.get(code)}
            unadjusted, adjusted = raw_groups.get(code), adjusted_groups.get(code)
            if unadjusted is not None:
                entry.update({f"raw_{key}": value for key, value in metrics(unadjusted, calendar).items()})
            if adjusted is not None:
                entry.update(metrics(adjusted, calendar))
            series = adjusted if adjusted is not None else unadjusted
            if series is not None:
                name = labels.get(code, code)
                chart = svg_chart(code, name, series, adjusted is not None, END)
                if chart:
                    charts.writestr(f"{code}.svg", chart)
                    index.append(f'<li><a href="{code}.svg">{code} {escape(name)}</a></li>')
            records.append(entry)
        charts.writestr("index.html", '<!doctype html><meta charset="utf-8"><h1>2025년 6월 30일까지 일별 종가</h1><ul>'
                        + "".join(index) + "</ul>")
    observed = pd.DataFrame(records).merge(prior, on="Code", how="left", validate="1:1",
                                           suffixes=("_2025_06", "_2024_12"))
    complete = observed.missing_market_sessions_2025_06.eq(0) & observed.cagr_to_june.notna()
    observed["수정주가 전 거래일 확보"] = complete
    observed["주가 우대 네 조건 충족"] = np.where(
        complete & observed.up_years.notna() & observed.recovery_within_two_years.notna(),
        np.where(observed.cagr_to_june.ge(.08) & observed.up_years.ge(7) & observed.mdd_to_june.round(12).ge(-.30)
                 & observed.recovery_within_two_years.eq(True), "충족", "미충족"),
        "미확인",
    )
    summary = {
        "조사 목록 종목코드": len(observed),
        "2025-06-30 원시 시세 관측 코드": int(raw.Date.eq(END).sum()),
        "수정주가 양 끝 확보": int(observed.cagr_to_june.notna().sum()),
        "수정주가 전 거래일 확보": int(complete.sum()),
        "상반기 수정주가 수익률 확보": int(observed.return_2025_h1.notna().sum()),
        "전 거래일 확보 중 CAGR 8% 이상": int((complete & observed.cagr_to_june.ge(.08)).sum()),
        "전 거래일 확보 중 연간 7회 이상 상승": int((complete & observed.up_years.ge(7)).sum()),
        "전 거래일 확보 중 MDD 30% 이내": int((complete & observed.mdd_to_june.round(12).ge(-.30)).sum()),
        "주가 우대 네 조건 충족": int(observed["주가 우대 네 조건 충족"].eq("충족").sum()),
        "일별 그래프": len(index),
    }
    notes = {
        "주가 마감일": "2025-06-30 종가 포함. 2025-07-01 이후 시세 제외.",
        "2025년 상반기": "2024-12-30 종가 대비 2025-06-30 종가 수익률.",
        "연간 상승 횟수": "2015~2024년 완결된 10개 연도. 2025년 상반기 별도.",
        "새 CAGR": "2014-12-30부터 2025-06-30까지의 실제 일수를 365.2425로 연율화.",
        "MDD·회복": "일별 수정종가 기준으로 마감일까지 계산. 마감일 미회복 기간은 별도로 표시.",
        "공시·ETF·제외 상태": "이전 엑셀의 기준일 유지. 2025-06-30 당시 투자 가능 모집단 기준 백테스트 아님.",
        "정책·AI/HBM": "기준일은 분석 구간 설정이며 기간 내 업종 촉매의 인과효과는 분리하지 않음.",
        "자료 범위": "조사 목록은 기존 목록과 마감일까지 KRX 미러 관측 코드의 합집합. 수정주가 없으면 raw_ 참고치만 표시.",
        "종합 순위": "배당 재투자·최신 지분·유동주식·재무·지배구조 등 필수 자료 보완 전까지 미확정.",
        "수정·원시 시세 출처": f"{PRICE_BASE} | {BASE}",
    }
    path = workbook_dir / "국내상장기업_2025상반기_보완.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, data in [
            ("조사 집계", pd.Series(summary).rename_axis("항목").reset_index(name="값")),
            ("분석 기준", pd.Series(notes).rename_axis("항목").reset_index(name="내용")),
            ("전체 관측 목록", observed),
            ("주가 우대 판정", observed[["Code", "name_in_price_series", "cagr_to_june", "up_years",
                                       "mdd_to_june", "recovery_within_two_years", "주가 우대 네 조건 충족"]]),
        ]:
            data.to_excel(writer, sheet_name=name, index=False, freeze_panes=(1, 2))
            writer.sheets[name].auto_filter.ref = writer.sheets[name].dimensions
    print(pd.Series(summary).to_string())


if __name__ == "__main__":
    main()
