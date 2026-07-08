# -*- coding: utf-8 -*-
"""전국 약국 전수 수집 → data/processed/pharmacy.parquet

방식: getParmacyListInfoInqire 를 numOfRows=1000 으로 페이지네이션.
  - 스모크 테스트 기준 totalCount 25,229 → 약 26콜 (일일 한도 1,000콜 내 여유)
  - PLAN.md 의 '시도 분할'은 트래픽 분산용이었으나 콜 수가 적어 불필요.
    시도 구분은 수집 후 주소(dutyAddr) 첫 토큰으로 산출한다.
  - 서버가 numOfRows 를 상한으로 자를 경우: 첫 페이지의 실제 반환 건수로
    페이지 크기를 확정하고 그 크기로 다시 페이지네이션 (오프셋 어긋남 방지)

DoD (PLAN.md P1):
  총 건수 상식 범위 확인 로그 / 좌표·영업시간 결측률 보고 / 시도별 건수 표
  + 자동 품질 리포트 → outputs/tables/quality_report.csv (CLAUDE.md §6)
    ※ 실측 검증 목적이 아니라 전처리 설계·기획서 '데이터 한계' 절의 재료

실행: .venv/Scripts/python scripts/01_collect_pharmacy.py [--refresh]
"""
import importlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pandas as pd

from utils import DATA_PROCESSED, TABLES_DIR, api_get, load_api_key, parse_egen_xml

parse_hhmm = importlib.import_module("04_preprocess_hours").parse_hhmm

URL = (
    "http://apis.data.go.kr/B552657/ErmctInsttInfoInqireService"
    "/getParmacyListInfoInqire"
)
PAGE_SIZE = 1000
OUT_PARQUET = DATA_PROCESSED / "pharmacy.parquet"

# 스모크 테스트(2026-07-07)로 확정한 필드 (docs/progress.md)
DUTYTIME_FIELDS = [f"dutyTime{i}{sc}" for i in range(1, 9) for sc in ("s", "c")]


def fetch_page(key, page, size, refresh):
    text = api_get(
        URL,
        {"serviceKey": key, "pageNo": page, "numOfRows": size},
        cache_name=f"pharmacy_p{page}_n{size}",
        refresh=refresh,
    )
    return parse_egen_xml(text)


def quality_report(df):
    """영업시간 품질 리포트 → outputs/tables/quality_report.csv

    쌍(약국×요일) 단위로 분류: 결측 / 파싱불가 / 시작=종료 / 자정넘김 / 24시간 표기.
    분류는 상호배타(먼저 걸린 범주로 계수). 04_preprocess_hours.py 의 파서와
    동일한 규칙(parse_hhmm)을 사용해 전처리 결과와 어긋나지 않게 한다.
    """
    n = len(df)
    rows = [("총 약국 수", n, "")]
    miss_coord = (df["wgs84Lat"].isna() | df["wgs84Lon"].isna()).sum()
    rows.append(("좌표 결측 약국", miss_coord, f"{miss_coord / n:.2%}"))

    pair_total = pair_missing = pair_unparsable = 0
    pair_equal = pair_overnight = pair_over_invalid = pair_24h = pair_normal = 0
    day_missing = {}  # 요일번호 → 결측 쌍 수
    for i in range(1, 9):
        s_col, c_col = df.get(f"dutyTime{i}s"), df.get(f"dutyTime{i}c")
        if s_col is None or c_col is None:
            day_missing[i] = n
            pair_total += n
            pair_missing += n
            continue
        for s, c in zip(s_col, c_col):
            pair_total += 1
            s_blank = pd.isna(s) or not str(s).strip()
            c_blank = pd.isna(c) or not str(c).strip()
            if s_blank or c_blank:  # 한쪽만 공란이어도 전처리(04)와 동일하게 정보 없음
                pair_missing += 1
                day_missing[i] = day_missing.get(i, 0) + 1
                continue
            o, e = parse_hhmm(s), parse_hhmm(c)
            if o is None or e is None:
                pair_unparsable += 1
            elif o == e:
                pair_equal += 1
            elif (o, e) == (0, 1440):
                pair_24h += 1
            elif e < o and (e + 1440 - o) > 20 * 60:
                pair_over_invalid += 1  # 자정넘김 스팬>20h = 오기입(무효)
            elif e < o:
                pair_overnight += 1
            else:
                pair_normal += 1

    rows.append(("영업시간 전결측 약국(8개 요일 모두 없음)",
                 df[[f"dutyTime{i}{sc}" for i in range(1, 9) for sc in "sc"
                     if f"dutyTime{i}{sc}" in df.columns]].isna().all(axis=1).sum(), ""))
    rows.append(("영업시간 쌍 전체(약국×8요일)", pair_total, ""))
    for name, v in [("쌍: 결측", pair_missing), ("쌍: 파싱불가", pair_unparsable),
                    ("쌍: 시작=종료(무효값)", pair_equal), ("쌍: 24시간 표기(0000~2400)", pair_24h),
                    ("쌍: 자정넘김(유효, 스팬≤20h)", pair_overnight),
                    ("쌍: 자정넘김 오기입(스팬>20h, 무효)", pair_over_invalid),
                    ("쌍: 정상", pair_normal)]:
        rows.append((name, v, f"{v / pair_total:.2%}"))
    day_label = {1: "월", 2: "화", 3: "수", 4: "목", 5: "금", 6: "토", 7: "일", 8: "공휴일"}
    for i in range(1, 9):
        v = day_missing.get(i, 0)
        rows.append((f"요일별 결측: {day_label[i]}(dutyTime{i})", v, f"{v / n:.2%}"))

    rep = pd.DataFrame(rows, columns=["지표", "값", "비율"])
    TABLES_DIR.mkdir(parents=True, exist_ok=True)
    out = TABLES_DIR / "quality_report.csv"
    rep.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n=== 품질 리포트 ===\n{rep.to_string(index=False)}")
    print(f"[저장] {out}")
    # 검산: 쌍 분류 합계 = 쌍 전체
    parts = (pair_missing + pair_unparsable + pair_equal + pair_24h
             + pair_overnight + pair_over_invalid + pair_normal)
    if parts != pair_total:
        sys.exit(f"[중단] 품질 리포트 검산 불일치: 분류 합 {parts} != 전체 {pair_total}")
    print(f"검산: 쌍 분류 합계 {parts} = 전체 {pair_total} → 일치")


def main():
    refresh = "--refresh" in sys.argv
    key = load_api_key()

    # 1페이지로 totalCount·실제 페이지 크기 확정
    items, total = fetch_page(key, 1, PAGE_SIZE, refresh)
    if total is None:
        sys.exit("[중단] 응답에 totalCount 가 없습니다 — API 응답 구조 확인 필요.")
    size = PAGE_SIZE
    if len(items) < PAGE_SIZE and len(items) < total:
        size = len(items)
        print(f"[감지] 서버가 페이지 크기를 {size}로 제한 → 크기 {size}로 재페이지네이션")
        items, total = fetch_page(key, 1, size, refresh)
    n_pages = -(-total // size)  # ceil
    print(f"totalCount = {total}, 페이지 크기 = {size}, 총 {n_pages}페이지 수집 시작")

    all_items = list(items)
    for page in range(2, n_pages + 1):
        page_items, _ = fetch_page(key, page, size, refresh)
        all_items.extend(page_items)
        print(f"  페이지 {page}/{n_pages} — 누적 {len(all_items)}건")

    df = pd.DataFrame(all_items)

    # ---------------------------------------------------------- 검산 1차
    print("\n=== 검산 ===")
    ok_count = len(df) == total
    print(f"수집 건수 {len(df)} vs totalCount {total} → {'일치' if ok_count else '불일치!'}")
    if not ok_count:
        sys.exit("[중단] 건수 불일치 — 데이터 정합성 문제. 캐시 삭제 후 --refresh 재시도 요망.")
    sane = 15_000 <= total <= 35_000
    print(f"상식 범위(약 2만±수천) 확인: {'OK' if sane else '경고 — 범위 밖!'}")
    dup_hpid = df["hpid"].duplicated().sum()
    print(f"hpid 중복: {dup_hpid}건" + ("" if dup_hpid == 0 else " — 확인 필요(제거하지 않고 보존)"))

    # ---------------------------------------------------------- 결측 보고
    df["wgs84Lat"] = pd.to_numeric(df.get("wgs84Lat"), errors="coerce")
    df["wgs84Lon"] = pd.to_numeric(df.get("wgs84Lon"), errors="coerce")
    n = len(df)
    miss_coord = (df["wgs84Lat"].isna() | df["wgs84Lon"].isna()).sum()
    present_duty = [f for f in DUTYTIME_FIELDS if f in df.columns]
    miss_hours_all = df[present_duty].isna().all(axis=1).sum() if present_duty else n
    print(f"좌표 결측: {miss_coord}건 ({miss_coord / n:.2%})")
    print(f"영업시간 전부 결측(주중 포함 전 요일 없음): {miss_hours_all}건 ({miss_hours_all / n:.2%})")

    # ---------------------------------------------------------- 시도별 건수
    df["sido"] = df["dutyAddr"].fillna("").str.split().str[0]
    print("\n=== 시도별 건수 ===")
    print(df["sido"].value_counts().to_string())

    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT_PARQUET, index=False)
    print(f"\n[저장] {OUT_PARQUET} ({len(df)}건, {len(df.columns)}컬럼)")

    quality_report(df)


if __name__ == "__main__":
    main()
