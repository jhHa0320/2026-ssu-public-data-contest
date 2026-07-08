# -*- coding: utf-8 -*-
"""주민등록 인구 CSV 로더·정합 확인 (PLAN.md P1 마지막 항목).

입력: data/raw/행정안전부_지역별(행정동) 성별 연령별 주민등록 인구수_20260630.csv
  (공공데이터포털 15097972, 기준 2026-06-30, 행정동 단위 3,618행)
출력:
  data/processed/population_dong.parquet     — 행정동: 코드·시도·시군구·읍면동·인구
  data/processed/population_sigungu.parquet  — 시군구 합산(행정기관코드 앞 5자리 기준)

정합 확인(불일치 시 즉시 중단 — CLAUDE.md §1 차단 조건):
  1) 계 = 남자 + 여자 (전 행)
  2) 전국 합계 상식 범위(4,900만~5,300만)
  3) 시군구 합산 후 전국 합계 보존
※ 세종특별자치시는 시군구명이 비어 있음 → 시군구명을 '세종특별자치시'로 채워
  단일 시군구로 취급 (행정 체계상 세종은 기초자치단체가 없음)

실행: .venv/Scripts/python scripts/03_load_population.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import DATA_PROCESSED, PROJECT_ROOT, read_csv_kr

SRC = PROJECT_ROOT / "data" / "raw" / "행정안전부_지역별(행정동) 성별 연령별 주민등록 인구수_20260630.csv"


def main():
    if not SRC.exists():
        sys.exit(f"[중단] 인구 CSV가 없습니다: {SRC}")
    df = read_csv_kr(SRC)
    print(f"원본: {len(df)}행 × {len(df.columns)}열, 기준연월 = {df['기준연월'].unique()}")

    # ------------------------------------------------------------ 정합 1·2
    bad = (df["계"] != df["남자"] + df["여자"]).sum()
    if bad:
        sys.exit(f"[중단] 계 != 남+여 불일치 {bad}행")
    total = int(df["계"].sum())
    print(f"정합1: 계=남+여 전 행 일치 / 전국 합계 {total:,}명")
    if not (49_000_000 <= total <= 53_000_000):
        sys.exit("[중단] 전국 합계가 상식 범위(4,900만~5,300만) 밖")

    # ------------------------------------------------------------ 행정동 테이블
    dong = df[["행정기관코드", "시도명", "시군구명", "읍면동명", "계"]].rename(
        columns={"행정기관코드": "code", "시도명": "sido", "시군구명": "sigungu",
                 "읍면동명": "dong", "계": "pop"}
    ).copy()
    dong["code"] = dong["code"].astype(str).str.zfill(10)
    # 세종은 시군구명이 빈 문자열/NaN 혼재 → 모두 결측으로 정규화 후 시도명으로 채움
    dong["sigungu"] = dong["sigungu"].fillna("").str.strip().replace("", None)
    n_sejong = dong["sigungu"].isna().sum()
    dong["sigungu"] = dong["sigungu"].fillna(dong["sido"])
    print(f"세종 처리: 시군구명 결측(빈 문자열 포함) {n_sejong}행 → 시도명으로 채움")
    dong["sigungu_code"] = dong["code"].str[:5]

    # ------------------------------------------------------------ 시군구 합산
    sgg = (dong.groupby(["sigungu_code", "sido", "sigungu"], as_index=False)["pop"]
           .sum())
    if int(sgg["pop"].sum()) != total:
        sys.exit(f"[중단] 시군구 합산 {sgg['pop'].sum():,} != 전국 {total:,}")
    print(f"정합3: 시군구 {len(sgg)}개 합산 = 전국 합계 보존")
    # 코드↔명칭 1:1 확인 (한 코드에 두 명칭이 붙으면 조인 오류 원인)
    dup = sgg["sigungu_code"].duplicated().sum()
    if dup:
        sys.exit(f"[중단] 시군구 코드 중복 {dup}건 — 명칭 불일치 의심")

    print("\n=== 시도별 인구·시군구 수 ===")
    by_sido = sgg.groupby("sido").agg(인구=("pop", "sum"), 시군구=("sigungu_code", "count"))
    print(by_sido.sort_values("인구", ascending=False).to_string())

    DATA_PROCESSED.mkdir(parents=True, exist_ok=True)
    dong.to_parquet(DATA_PROCESSED / "population_dong.parquet", index=False)
    sgg.to_parquet(DATA_PROCESSED / "population_sigungu.parquet", index=False)
    print(f"\n[저장] population_dong.parquet ({len(dong)}행) / "
          f"population_sigungu.parquet ({len(sgg)}행)")


if __name__ == "__main__":
    main()
