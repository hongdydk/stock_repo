# 국내 상장기업 장기 복리 성장주 조사

현재 결과는 KRX 시세·종목·상장폐지 미러, 공개 공시 미러와 ETF 스냅샷을 결합한 1차 조사다. 결과표의 모집단에는 보통주 여부가 아직 확인되지 않은 종목이 포함된다. 분석 실패·미확인은 공식 데이터 부족을 의미한다. 관측 집합에서 제외됐다는 의미로 해석할 수 없다.

## 재실행

Python 3.12에서 저장소를 작업 디렉터리로 두고 실행한다.

```bash
python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/collect.py
.venv/bin/python scripts/collect_mirrors.py
.venv/bin/python scripts/analyze.py
```

`collect.py`는 커밋을 고정한 [FinanceData marcap](https://github.com/FinanceData/marcap/tree/17e877a031e4292aeee91e01dfa28a44c02298f3) Parquet로 2014~2024년을 수집한다. `collect_mirrors.py`는 Git과 Git LFS가 필요하다. 2026-12-01 KRX/KIND 목록·폐지 미러, 2014년 12월~2024년 12월 pykrx 수정 시세, OpenDART 지분·EPS·배당 미러, FTC 계열사 원장과 ETF 스냅샷을 내려받는다. 수정 시세는 Git LFS에 선언된 SHA-256과 대조한다. 2025~2026년 주가와 수익률은 평가에 사용하지 않는다.

- [KRX/KIND 목록·폐지 미러](https://github.com/FinanceData/fdr_krx_data_cache/tree/0d655102b0ea9da44a51831f65e26307097ba4da/data/listing)
- [pykrx/Naver 수정시세 미러](https://github.com/ChaneHaDa/krx-json-data/tree/6e1eba95f300482039ee5adcfbf0b1e0979cbfc5/AdjustedPrice)
- [DART 정형 공시 미러](https://github.com/eddmpython/dartlab/tree/a08326ea06c003bcfaad886523083788bb2484aa/tests/fixtures/dart/scan/report)
- [2025년 공정위 기업집단 원장 미러](https://github.com/yoorobo/chaebol-explorer/tree/9dbc39caeef45c296868f085c1ab9d94d604e546/infra/source/ftc)
- [ETF 비중 스냅샷 미러](https://github.com/starpilpython/stock_dashboard/tree/2f4f092fc909eebf6a136d7f0cfa03b5d0699b25/data)
- [2026-12-02 액티브 ETF 비중 변동 스냅샷](https://github.com/se2in/ETF_KRX/blob/2ae69559f2e8771df7fc993562f073270f4d8ecd/docs/index.html)


## 추가 원장

`inputs/`에 UTF-8 CSV를 놓는다. 빈 값은 미확인으로 유지한다. 종목코드는 선행 0을 보존한다. 출처에는 원문 URL 또는 식별 가능한 공시번호를 기록한다. 백분율은 소수로 입력한다. 날짜는 YYYY-MM-DD로 통일한다. 재무 금액 단위는 원이다.

| 파일 | 필수 열과 규칙 |
|---|---|
| `companies.csv` | `Code,security_type,domicile,group_is_sk,suspended,delisting_process,controller,free_float,industry,as_of,source`. 보통주 `common`, 한국 `KR`. 계열·정지·절차는 확인된 경우에만 0/1. 지분율은 최대주주 및 특수관계인 합산. 유동주식은 자사주, 지배주주와 확인 가능한 전략적·보호예수 보유분의 중복을 제거해 산정. 산업 분류는 전 종목에서 동일한 분류체계 사용. |
| `prices.csv` | `Code,Date,adj_close,total_return_index,source`. 수정종가는 분할·병합·권리 등 기업행사를 일관되게 반영하되 현금배당 효과는 제외. 총수익 지수는 배당 재투자를 반영한 별도 계열. |
| `annual_financials.csv` | `Code,year,eps,operating_profit,roe,roic,operating_cash_flow,capital_expenditure,issued_shares,payout_ratio,dps,as_of,source`. 가능한 한 동일 회계 기준의 연결 연간 실적을 사용하고, 주당 지표를 기업행사에 맞게 정규화. 자본적 지출은 양수. ROE는 지배주주 순이익/평균 지배주주 지분, ROIC는 세후 영업이익/평균 영업투하자본을 원칙으로 사용. 금융업 등 비교 불가능한 ROIC는 미확인으로 표시. |
| `review.csv` | `Code,shareholder_policy,capital_allocation,buybacks_cancellations,spin_offs_minority_treatment,competitive_advantage,organic_growth,review_score,review_as_of,review_source`. 각 항목에 공시로 확인한 근거와 판단을 기록. 점수는 여섯 항목 동등 가중 평균, 각 0(부정적 근거), 0.5(혼재), 1(긍정적 근거). 미확인 항목이 있으면 점수 공란. |
| `etfs.csv` | `fund,as_of,Code,weight,complete,source`. 운용사 전체 편입원장으로 확인한 경우에만 해당 상품·기준일 전 행에 `complete=1`. 가능한 한 비중 합계에 현금과 기타 노출을 포함하고, 파생·해외종목·현금 등은 국내 종목 코드와 충돌하지 않는 식별자를 사용. 후보를 보유한 ETF의 전체 목록이라고 보고하려면 국내 ETF 전체 상품군이 원장에 포함됐는지 별도로 확인해야 한다. |

공식 원장 확보 경로는 [KRX](https://data.krx.co.kr), [KIND](https://kind.krx.co.kr), [OpenDART](https://opendart.fss.or.kr), [기업집단포털](https://egroup.go.kr), ETF 운용사의 구성종목 공시다. 현 인스턴스에서 이들 사이트에 대한 HTTPS 연결이 프록시 HTTP 403으로 차단됐다. OpenDART 키는 런타임에 제공되지 않았다. 필요한 접근이 허용되거나 공식 원본 파일을 제공받으면 원문과 기준일을 검증한 뒤 위 형식으로 정규화할 수 있다.

## 평가 규칙과 한계

- 각 시장의 2014년 말부터 2024년 말까지 마지막 표본 거래일을 공통 기준으로 사용한다. 2023년 말까지의 CAGR·연간 상승 횟수·최대낙폭·회복·총수익률을 계산할 수 있도록 구성했다. 이는 밸류업 정책 전후 비교이며 정책의 인과효과 추정은 아니다.
- 연간 수익률은 직전 연말 대비다. 10년 전 구간이나 연말 가격이 없는 신규 상장 종목은 별도 기간을 보여 주되 10년 순위에 넣지 않는다. 일별 최대낙폭은 종가 기준이고 회복은 직전 고점과 같거나 높아질 때까지의 달력 일수다. 아직 회복되지 않은 구간이 2년 미만이면 통과 여부는 미확인이다. 2년을 초과했다면 해당 조건에서 탈락이다.
- `raw_`는 비수정 종가, 상장주식 수, 거래량 원자료에서 계산한 참고치다. 액면분할·분할·합병 전후 비연속 가격이 포함될 수 있다. 거래량 0일 수만으로 거래정지를 판정하지 않는다. 상장주식 수와 회사 발행주식 수는 별도 지표다.
- 2014~2024년 기간 관측 코드, 2026-12-01 스냅샷, 관측 기간에 상장 이력이 있는 폐지 원장의 합집합을 본다. 상장폐지 원장에는 우선주 및 기타 증권도 있다. 폐지된 코드가 최신 스냅샷에도 있으면 자동 폐지 확정에서 제외한다. 코드 승계와 재사용 및 수정주가 미러의 폐지 종목 누락으로 생존자 편향이 남는다.
- `disclosed_controller`는 DART 정형 미러의 종목별 최신 보고서 중 보통주 합계 행을 종목코드·명칭으로 대조한 값이다. 최신 스냅샷일의 필수 지분 조건을 대신하지 않는다. EPS·배당 참고 시트는 공시된 연결 EPS, 현금배당성향, 보통주 DPS의 연도별 자료다. 배당 재투자 수익률에는 배당락일과 기업행사 보정이 별도로 필요하다.
- 2025년 FTC 계열사 명단과 최신 코드의 이름이 일치하는 SK 기업은 해당 출처일 기준 제외했다. 명단 비일치만으로 SK 계열 여부를 판정하지 않았다.
- KODEX AI전력핵심설비와 WON 초대형IB&금융지주는 2026-04-30 원장, WON 피지컬AI TOP2플러스액티브는 2026-12-02 비중 변동분이다. 세 상품 동시점 비교와 피지컬AI 전체 편입 비중은 미확인이다.

- EPS·영업이익·DPS 성장률은 최신 연간 회계연도와 정확히 10년 전 사이의 CAGR이다. 기준 값이 0 이하이면 성장률을 산출하지 않는다. 잉여현금흐름은 영업현금흐름에서 자본적 지출을 뺀 값이다. 승인된 보통주 필수 조건과 전체 평가 자료를 확인한 종목만 순위에 포함한다.
- 종합 점수는 우대 조건 충족 30%, 주가 지표 순위 25%, 실적 성장·수익성 지표 순위 25%, 정성 평가 20%로 설정했다. 필수 제외 조건과 우대 조건은 별도로 처리한다. 20개 우선 검토는 상위 50개 중 점수순이다.
- ETF 종목 중복은 동일 종목코드, 산업 중복은 후보가 속한 산업에 대한 편입 비중이다. 분류 미확인 편입 비중은 따로 보고한다. 후보나 전체 편입 내역이 없으면 중복 비중을 미확인으로 둔다.

## 2025년 상반기 마감으로 재실행

기존 조사 엑셀과 기준 입력을 생성한 뒤 같은 작업 디렉터리에서 실행한다.

```bash
.venv/bin/python scripts/collect_june.py
.venv/bin/python scripts/analyze_june.py
```

보완본의 시세 마감일은 2025-06-30 종가다. 2023년 말·2024년 말 지표와 기존 공시 및 ETF 기준일을 보존한다. 2025년 상반기는 연간 상승 횟수에 더하지 않는다. 마감일까지의 CAGR은 실제 경과 일수로 연율화한다. 2025년 하반기 및 2026년 주가를 사용하지 않는다. 공시와 ETF의 관측일이 시세 마감일보다 늦을 수 있으므로 이 보완본을 당시 투자 가능 모집단으로 수행한 백테스트로 해석할 수 없다.


## 시각화 보고서

[국내 장기 성장주 조사와 ETF 편입 분석](docs/index.html)은 브라우저에서 열 수 있다. 주가 선별 과정, 참고 종목, ETF 편입 비중·종목 수, 기존 보유 ETF와의 종목·산업 중복을 표시한다. 상세 원장은 `docs/data/`의 Markdown 표 세 파일로 제공한다.

2025년 상반기 분석 엑셀과 ETF 원장을 준비한 뒤 같은 작업 디렉터리에서 `.venv/bin/python scripts/build_docs.py`를 실행하면 HTML과 Markdown을 다시 생성할 수 있다.


## 저장소 구조

```text
scripts/            데이터 수집, 분석, 보고서 생성
  templates/        시각화 보고서 HTML 템플릿
docs/               브라우저에서 여는 보고서
  data/             보고서의 종목·ETF Markdown 표
results/
  workbooks/        조사 엑셀
  charts/           종목별 그래프 ZIP
  archives/         재실행용 코드 ZIP
  logs/             로컬 실행 로그
data/               로컬 원천 데이터 캐시
inputs/             선택 입력 원장
```

조사 자료는 [상반기 보완 엑셀](results/workbooks/국내상장기업_2025상반기_보완.xlsx), [상반기 주가 그래프](results/charts/2025상반기_주가그래프.zip), [재실행 코드](results/archives/재실행_Python_코드.zip)에서 확인할 수 있다. 원천 데이터 캐시, 선택 입력 원장 및 로그는 로컬에서 관리한다.
