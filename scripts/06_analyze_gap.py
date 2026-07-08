# -*- coding: utf-8 -*-
"""의료 공백 분석 본체 (CLAUDE.md §8-C-3·4·5).

입력: access_grid.parquet(지역×168h+공휴일24h 영업 약국 수·인구),
      emergency.parquet(응급의료기관 좌표), pharmacy.parquet(약국 좌표),
      population_dong.parquet(입지 후보용 행정동 인구)
출력(outputs/tables/):
  gap_ranking.csv     — 229개 지역 전체의 공백 지표(심야·일요일·공휴일·하위10%)
  double_gap_top.csv  — 이중 공백(공백 + 응급의료기관 원거리) 상위 지역
  site_candidates.csv — 이중 공백 지역 내 인구 상위 행정동(공공심야약국 입지 후보)

정의:
  접근성(r,t) = t에 영업 중인 r 소재 약국 수 / r 인구 × 10,000  (§8-C-2)
  심야 = 22시~익일 06시(시각 기준 22,23,0~5시 슬롯, 주 56슬롯)
  공백 시간 = 해당 구간에서 영업 약국 0곳(절대 공백) 또는
              접근성 전국 하위 10%(상대 공백)인 슬롯 수
  이중 공백 = 심야 전 구간(주 56시간) 절대 공백 지역(가장 극단적 공백) 중
              응급의료기관 직선거리 내림차순 상위 N (2026-07-08 검토 반영:
              기존 '심야 공백>0' 필터는 224/229 통과라 변별력이 없었음)
  지역 대표점 = 지역 내 약국 좌표의 중앙값 (경계 데이터 없이 산출.
              약국 수가 적은 지역은 대표점 분산이 큼 — 기획서 한계에 명시)

실행: .venv/Scripts/python scripts/06_analyze_gap.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pandas as pd

from utils import DATA_PROCESSED, TABLES_DIR

N_SITE_REGIONS = 10  # 이중 공백 상위 N개 지역
N_DONG_PER_REGION = 3  # 지역당 입지 후보 행정동 수


def haversine_km(lat1, lon1, lat2, lon2):
    """두 좌표 배열 간 직선거리(km). lat2/lon2 는 1차원 배열."""
    r = 6371.0
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dp, dl = np.radians(lat2 - lat1), np.radians(lon2 - lon1)
    a = np.sin(dp / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dl / 2) ** 2
    return 2 * r * np.arcsin(np.sqrt(a))


def main():
    ag = pd.read_parquet(DATA_PROCESSED / "access_grid.parquet")
    ccols = [f"c{h:03d}" for h in range(168)]
    chcols = [f"ch{h:02d}" for h in range(24)]
    counts = ag[ccols].values.astype(int)  # (R, 168)
    hol = ag[chcols].values.astype(int)  # (R, 24)
    pop = ag["pop"].values.astype(float)
    R = len(ag)
    print(f"지역 {R}개, 총 인구 {pop.sum():,.0f}명, 총 약국 {ag['n_pharmacy'].sum():,}곳")

    access = counts / pop[:, None] * 10_000  # 접근성(인구 1만 명당)

    # ------------------------------------------------- 구간 정의(시각 기준)
    hour_of_day = np.arange(168) % 24
    night_mask = (hour_of_day >= 22) | (hour_of_day < 6)  # 주 56슬롯
    sunday_mask = np.zeros(168, dtype=bool)
    sunday_mask[144:168] = True
    assert night_mask.sum() == 56 and sunday_mask.sum() == 24

    # 절대 공백(영업 0곳)
    zero = counts == 0
    night_zero = zero[:, night_mask].sum(axis=1)  # /56
    sunday_zero = zero[:, sunday_mask].sum(axis=1)  # /24
    week_zero = zero.sum(axis=1)  # /168
    holiday_zero = (hol == 0).sum(axis=1)  # /24

    # 상대 공백(전국 하위 10%) — 슬롯별 임계값. 심야엔 대부분 0이므로
    # 임계값이 0이 되어 절대 공백과 수렴한다(의도된 동작).
    p10 = np.percentile(access, 10, axis=0)  # (168,)
    gap = zero | (access <= p10[None, :])
    gap_week = gap.sum(axis=1)
    gap_night = gap[:, night_mask].sum(axis=1)

    rank = ag[["sido", "region", "pop", "n_pharmacy"]].copy()
    rank["심야공백h_56중"] = night_zero
    rank["일요일공백h_24중"] = sunday_zero
    rank["공휴일공백h_24중"] = holiday_zero
    rank["주간공백h_168중"] = week_zero
    rank["하위10%포함공백h_168중"] = gap_week
    rank["심야_하위10%포함h_56중"] = gap_night
    rank = rank.sort_values(["심야공백h_56중", "일요일공백h_24중", "pop"],
                            ascending=[False, False, False]).reset_index(drop=True)

    TABLES_DIR.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------- 이중 공백
    ph = pd.read_parquet(DATA_PROCESSED / "pharmacy.parquet")
    em = pd.read_parquet(DATA_PROCESSED / "emergency.parquet").dropna(subset=["wgs84Lat", "wgs84Lon"])
    print(f"응급의료기관 좌표 보유 {len(em)}곳으로 거리 계산")
    # 05와 동일한 매핑으로 지역 대표점(약국 좌표 중앙값) 산출
    import importlib
    m05 = importlib.import_module("05_build_grid")
    raw_sgg = pd.read_parquet(DATA_PROCESSED / "population_sigungu.parquet")
    raw_sgg["region"] = raw_sgg["sigungu"].str.split().str[0]
    region_keys = set(zip(raw_sgg["sido"], raw_sgg["region"]))
    mk = ph["dutyAddr"].map(lambda a: m05.match_region(a, region_keys))
    ph = ph.assign(_k=mk).dropna(subset=["_k", "wgs84Lat", "wgs84Lon"])
    cent = (ph.assign(sido=ph["_k"].str[0], region=ph["_k"].str[1])
            .groupby(["sido", "region"])[["wgs84Lat", "wgs84Lon"]].median().reset_index())
    er_lat, er_lon = em["wgs84Lat"].values, em["wgs84Lon"].values
    cent["응급기관최근접km"] = [
        haversine_km(row.wgs84Lat, row.wgs84Lon, er_lat, er_lon).min()
        for row in cent.itertuples()
    ]
    rank = rank.merge(cent[["sido", "region", "응급기관최근접km"]], on=["sido", "region"], how="left")
    rank.to_csv(TABLES_DIR / "gap_ranking.csv", index=False, encoding="utf-8-sig")

    # 심야 전 구간(56h) 공백 지역 중 응급의료기관 원거리 상위 (§8-C-4)
    gap_regions = rank[rank["심야공백h_56중"] == 56].copy()
    print(f"\n이중 공백 후보(심야 전 구간 공백 지역): {len(gap_regions)}개")
    if not gap_regions["응급기관최근접km"].notna().all():
        sys.exit("[중단] 응급기관 거리 결측 지역 존재 — 대표점 좌표 확인 필요 (무경고 탈락 방지)")
    double_gap = gap_regions.sort_values("응급기관최근접km", ascending=False).head(N_SITE_REGIONS)
    double_gap.to_csv(TABLES_DIR / "double_gap_top.csv", index=False, encoding="utf-8-sig")

    # ------------------------------------------------- 입지 후보 (§8-C-5)
    dong = pd.read_parquet(DATA_PROCESSED / "population_dong.parquet")
    dong["region"] = dong["sigungu"].str.split().str[0]
    ph_keyed = ph.assign(sido=ph["_k"].str[0], region=ph["_k"].str[1])
    cands = []
    for row in double_gap.itertuples():
        top = (dong[(dong["sido"] == row.sido) & (dong["region"] == row.region)]
               .nlargest(N_DONG_PER_REGION, "pop"))
        sub = ph_keyed[(ph_keyed["sido"] == row.sido) & (ph_keyed["region"] == row.region)]
        for d in top.itertuples():
            # 지정 가능성 확인: 후보 행정동 관내 기존 약국 수(주소 문자열 매칭 —
            # 읍·면은 주소에 그대로 나타나 신뢰 가능, '동'은 법정동≠행정동으로 근사치)
            n_in_dong = int(sub["dutyAddr"].str.contains(d.dong, regex=False).sum())
            cands.append({"sido": row.sido, "region": row.region,
                          "후보행정동": d.dong, "행정동인구": d.pop,
                          "행정동내약국수(주소기준)": n_in_dong,
                          "지역내약국수": int(row.n_pharmacy),
                          "심야공백h": row.심야공백h_56중, "일요일공백h": row.일요일공백h_24중,
                          "응급기관최근접km": round(row.응급기관최근접km, 1)})
    sites = pd.DataFrame(cands)
    sites.to_csv(TABLES_DIR / "site_candidates.csv", index=False, encoding="utf-8-sig")

    # ------------------------------------------------- 핵심 수치·검산
    print("\n=== 기획서 핵심 수치 ===")
    nat = counts.sum(axis=0)
    night_hours_idx = np.where(night_mask)[0]
    k1 = int((night_zero > 0).sum())
    k2 = int((night_zero == 56).sum())
    k2_pop = int(rank.loc[rank["심야공백h_56중"] == 56, "pop"].sum())
    k2_nongun = int((~rank.loc[rank["심야공백h_56중"] == 56, "region"].str.endswith("군")).sum())
    k3 = int((sunday_zero == 24).sum())
    k4 = nat[night_hours_idx].mean()
    print(f"1. 심야(22~06시) 절대 공백을 1시간이라도 겪는 지역: {k1}/{R}개")
    print(f"2. 심야 전 구간(주 56시간) 영업 약국 0곳인 지역: {k2}/{R}개"
          f" — 거주 인구 합 {k2_pop:,}명, 그중 군이 아닌 시·구 {k2_nongun}개")
    print(f"3. 일요일 24시간 내내 영업 약국 0곳인 지역: {k3}/{R}개")
    print(f"4. 심야 시간대 전국 영업 약국 수 평균: {k4:,.0f}곳 (주간 10시 {nat[10]:,}곳 대비)")
    print(f"   시각별(요일 평균): 20시 {int(counts.sum(axis=0).reshape(7,24)[:, 20].mean()):,}곳"
          f" / 22시 {int(counts.sum(axis=0).reshape(7,24)[:, 22].mean()):,}곳"
          f" / 23시 {int(counts.sum(axis=0).reshape(7,24)[:, 23].mean()):,}곳"
          f" / 0시 {int(counts.sum(axis=0).reshape(7,24)[:, 0].mean()):,}곳")
    print(f"5. 이중 공백(심야 전 구간 공백 ∩ 응급기관 원거리) 상위 {len(double_gap)}개 지역,"
          f" 입지 후보 행정동 {len(sites)}곳 제시")

    print("\n=== 심야 공백 랭킹 상위 10 ===")
    print(rank.head(10)[["sido", "region", "pop", "n_pharmacy", "심야공백h_56중",
                         "일요일공백h_24중", "응급기관최근접km"]].to_string(index=False))
    print("\n=== 이중 공백 상위 ===")
    print(double_gap[["sido", "region", "pop", "심야공백h_56중", "응급기관최근접km"]].to_string(index=False))

    # 검산 1차: 정의 재계산 대조 (독립 구현 대조는 99_verify.py가 수행)
    recheck = int(((counts[:, night_mask] == 0).sum(axis=1) > 0).sum())
    if recheck != k1:
        sys.exit(f"[중단] 검산 불일치: 심야 공백 지역 수 {k1} vs 재계산 {recheck}")
    if int(rank["pop"].sum()) != int(pop.sum()):
        sys.exit("[중단] 검산 불일치: 랭킹 인구 합 != 원천 인구 합")
    print("\n검산 1차: 공백 지역 수·인구 총합 재계산 일치")
    print(f"[저장] gap_ranking.csv({len(rank)}행) / double_gap_top.csv({len(double_gap)}행) / "
          f"site_candidates.csv({len(sites)}행)")


if __name__ == "__main__":
    main()
