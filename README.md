# 빈 시간의 지도 — 주 168시간 분석으로 찾은 심야 의약품 사각지대

2026 공공데이터 활용 아이디어 경진대회(숭실대) 출품작의 **분석 코드·산출물 저장소**입니다.
전국 약국 25,229곳의 요일별 영업시간을 주 168시간(7일×24시간) 그리드로 재구성해
"언제, 어디에서 영업 중인 약국이 0곳이 되는가"를 정량화하고, 응급의료기관 거리와
결합해 공공심야약국 신규 지정 우선순위를 제안합니다.

## 핵심 결과 (2026-07 수집 기준)

- 주간(평일 10시) 전국 영업 약국 **24,846곳** → 심야(22~06시) 평균 **141곳** (약 176곳 중 1곳)
- 전국 기초자치단체 229곳 중 **225곳**이 심야 '약국 0곳' 시간을 경험, **74곳은 심야 전 구간(주 56시간) 공백** — 거주 인구 합 **4,672,260명**
- 공백의 2유형: 원거리형 62개 군(응급의료기관 20km 초과 6개 군) + 도시형 12개 시·구(김포시 48.4만 명 등)
- 이중 공백(심야 전 구간 공백 ∩ 응급기관 원거리) 상위 10개 지역과 입지 후보 행정동 30곳(기존 약국 보유 26곳) 제시

![심야 약국 공백 단계구분도](outputs/figures/fig4_choropleth.png)

## 재현 방법

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # (macOS/Linux: .venv/bin/pip)

# 1) 공공데이터포털(data.go.kr)에서 아래 두 API 활용신청 후 인증키 발급
#    - 전국 약국 정보 조회 서비스 (15000576)
#    - 전국 응급의료기관 정보 조회 서비스 (15000563)
# 2) 단계구분도까지 재현하려면 SGIS(sgis.kostat.go.kr) 인증키 발급
# 3) .env.example 을 .env 로 복사해 키 입력

# 실행 순서 (각 스크립트는 단독 실행 가능, API 원응답은 data/raw/에 캐시됨)
.venv/Scripts/python scripts/01_collect_pharmacy.py    # 약국 수집 + 품질 리포트
.venv/Scripts/python scripts/02_collect_emergency.py   # 응급의료기관 수집
.venv/Scripts/python scripts/03_load_population.py     # 인구 적재·정합 확인*
.venv/Scripts/python scripts/04_preprocess_hours.py    # 168시간 그리드 (파서 테스트 포함)
.venv/Scripts/python scripts/05_build_grid.py          # 지역×시간대 집계
.venv/Scripts/python scripts/06_analyze_gap.py         # 공백·이중 공백·입지 후보
.venv/Scripts/python scripts/07_visualize.py           # 그림 1~3
.venv/Scripts/python scripts/08_choropleth.py          # 그림 4 (SGIS 키 필요)
.venv/Scripts/python scripts/99_verify.py              # 검산: 독립 구현으로 전수 재계산·대조
```

\* 인구 CSV는 [공공데이터포털 15097972](https://www.data.go.kr/data/15097972/fileData.do)
(행정안전부_지역별(행정동) 성별 연령별 주민등록 인구수, 2026-06-30 기준)를 내려받아
`data/raw/`에 두면 됩니다.

## 신뢰성 장치

- **전수 품질 리포트**: 영업시간 쌍 201,832개를 결측/무효/오기입/24시간/자정넘김으로 분류 (`outputs/tables/quality_report.csv`)
- **오기입 방어**: 자정넘김 스팬 20시간 초과(마감이 개점 직전인 오전/오후 오기입 패턴)는 무효 처리
- **2중 검산**: 각 스크립트의 자체 검산 + `99_verify.py`가 전처리와 **다른 독립 구현(구간 교차 판정식)**으로 그리드 25,229×168셀을 전수 재구성·대조하고 기획서 인용 수치 전 항목을 재계산
- 수치↔원천 대조표: `docs/evidence_map.md`

## 활용 데이터 (전부 개방 데이터)

| 데이터 | 제공기관 | 형태·갱신 | 출처 |
|---|---|---|---|
| 전국 약국 정보 조회 서비스 | 국립중앙의료원 | 오픈API·상시 | [data.go.kr/15000576](https://www.data.go.kr/data/15000576/openapi.do) |
| 전국 응급의료기관 정보 조회 서비스 | 국립중앙의료원 | 오픈API·상시 | [data.go.kr/15000563](https://www.data.go.kr/data/15000563/openapi.do) |
| 지역별(행정동) 주민등록 인구수 | 행정안전부 | CSV·매월 | [data.go.kr/15097972](https://www.data.go.kr/data/15097972/fileData.do) |
| 행정구역 경계 | 통계청 SGIS | 오픈API·매년 | [sgis.kostat.go.kr](https://sgis.kostat.go.kr) |

## 라이선스

코드는 [MIT License](LICENSE)를 따릅니다. 수집 데이터의 저작권과 이용 조건은 각 제공기관의
공공데이터 이용허락 조건(이용 제한 없음, 출처 표시)을 따르며, 이 저장소는 원본 데이터를
재배포하지 않습니다(재현 스크립트만 제공).
