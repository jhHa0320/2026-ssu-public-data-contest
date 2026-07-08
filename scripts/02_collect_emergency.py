# -*- coding: utf-8 -*-
"""전국 응급의료기관 목록·위치 수집 → data/processed/emergency.parquet

스모크 테스트로 확정: 오퍼레이션 getEgytListInfoInqire, totalCount 534,
좌표(wgs84Lat/Lon)·기관분류(dutyEmcls/Name) 포함 → 목록 오퍼레이션 하나로 충분.

DoD (PLAN.md P1): 건수·결측 보고

실행: .venv/Scripts/python scripts/02_collect_emergency.py [--refresh]
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pandas as pd

from utils import DATA_PROCESSED, api_get, load_api_key, parse_egen_xml

URL = "http://apis.data.go.kr/B552657/ErmctInfoInqireService/getEgytListInfoInqire"
PAGE_SIZE = 1000
OUT_PARQUET = DATA_PROCESSED / "emergency.parquet"


def main():
    refresh = "--refresh" in sys.argv
    key = load_api_key()

    all_items, page, total = [], 1, None
    while total is None or len(all_items) < total:
        text = api_get(
            URL,
            {"serviceKey": key, "pageNo": page, "numOfRows": PAGE_SIZE},
            cache_name=f"emergency_p{page}_n{PAGE_SIZE}",
            refresh=refresh,
        )
        items, total = parse_egen_xml(text)
        if not items:
            break
        all_items.extend(items)
        print(f"  페이지 {page} — 누적 {len(all_items)}/{total}건")
        page += 1

    df = pd.DataFrame(all_items)

    print("\n=== 검산 ===")
    ok = len(df) == total
    print(f"수집 건수 {len(df)} vs totalCount {total} → {'일치' if ok else '불일치!'}")
    if not ok:
        sys.exit("[중단] 건수 불일치 — 캐시 삭제 후 --refresh 재시도 요망.")
    dup = df["hpid"].duplicated().sum()
    print(f"hpid 중복: {dup}건")

    df["wgs84Lat"] = pd.to_numeric(df.get("wgs84Lat"), errors="coerce")
    df["wgs84Lon"] = pd.to_numeric(df.get("wgs84Lon"), errors="coerce")
    n = len(df)
    miss_coord = (df["wgs84Lat"].isna() | df["wgs84Lon"].isna()).sum()
    print(f"좌표 결측: {miss_coord}건 ({miss_coord / n:.2%})")

    print("\n=== 기관 분류별 건수 ===")
    print(df["dutyEmclsName"].value_counts().to_string())

    df["sido"] = df["dutyAddr"].fillna("").str.split().str[0]
    print("\n=== 시도별 건수 ===")
    print(df["sido"].value_counts().to_string())

    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    df.to_parquet(OUT_PARQUET, index=False)
    print(f"\n[저장] {OUT_PARQUET} ({len(df)}건, {len(df.columns)}컬럼)")


if __name__ == "__main__":
    main()
