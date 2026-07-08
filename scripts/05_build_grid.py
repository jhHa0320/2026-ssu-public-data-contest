# -*- coding: utf-8 -*-
"""시군구×168시간 '영업 중 약국 수' 그리드 생성 (CLAUDE.md §8-C-2 전 단계).

입력: pharmacy.parquet(주소), hours_grid.parquet(168h 불리언), population_sigungu.parquet
출력: data/processed/access_grid.parquet
  — 지역 행: sido, region, pop, n_pharmacy + c000~c167(영업 약국 수)
  — 접근성(인구 1만 명당)은 06에서 cnt/pop×10,000 으로 계산

지역 단위 = 기초자치단체(시·군·자치구). 일반구('성남시 분당구', '부천시 원미구'
등)는 모(母)시로 합산한다 — 일반구는 자치단체가 아니라 정책(공공심야약국 지정)
단위로 부적합하고, 약국 주소에 일반구가 없는 경우(부천·화성 등 신설구)가 많아
주소 기반 매핑도 시 단위가 안정적이다.

약국→지역 매핑: 주소 문자열 파싱(시도 축약형 표준화, 일반구 토큰 무시).
좌표 기반이 아니라 주소 기반 — 경계 데이터 불필요.
매핑 실패 약국은 제외하되 건수·비율을 보고 (1% 초과 시 중단).

검산: 시군구 그리드 열 합 = 매핑된 약국의 전국 슬롯별 영업 수 (전 슬롯 일치 필수)

실행: .venv/Scripts/python scripts/05_build_grid.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pandas as pd

from utils import DATA_PROCESSED

# 주소 첫 토큰(시도) 표준화 — 축약형·구명칭 → 인구 통계의 정식 명칭
SIDO_MAP = {
    "서울": "서울특별시", "부산": "부산광역시", "대구": "대구광역시", "인천": "인천광역시",
    "광주": "광주광역시", "대전": "대전광역시", "울산": "울산광역시", "세종": "세종특별자치시",
    "경기": "경기도", "강원": "강원특별자치도", "강원도": "강원특별자치도",
    "충북": "충청북도", "충남": "충청남도",
    "전북": "전북특별자치도", "전라북도": "전북특별자치도", "전남": "전라남도",
    "경북": "경상북도", "경남": "경상남도", "제주": "제주특별자치도", "제주도": "제주특별자치도",
}


# 옛 명칭 → 현행 기초자치단체명 (주소 데이터에 잔존하는 개명 전 표기)
REGION_ALIAS = {
    ("인천광역시", "남구"): "미추홀구",  # 2018년 개명
}


def normalize_sido(token):
    return SIDO_MAP.get(token, token)


def match_region(addr, region_keys):
    """주소 → (sido, region) 또는 None. region = 기초자치단체명."""
    tokens = str(addr).split()
    if len(tokens) < 2:
        return None
    sido = normalize_sido(tokens[0])
    if sido == "세종특별자치시":
        return (sido, "세종특별자치시")
    region = REGION_ALIAS.get((sido, tokens[1]), tokens[1])
    key = (sido, region)  # 일반구 토큰(tokens[2])은 무시 — 시 단위로 흡수
    return key if key in region_keys else None


def main():
    ph = pd.read_parquet(DATA_PROCESSED / "pharmacy.parquet")
    grid = pd.read_parquet(DATA_PROCESSED / "hours_grid.parquet")
    raw_sgg = pd.read_parquet(DATA_PROCESSED / "population_sigungu.parquet")
    assert (ph["hpid"].values == grid["hpid"].values).all(), "hpid 순서 불일치"

    # 일반구('성남시 분당구') → 모시('성남시')로 합산해 기초자치단체 테이블 구성
    raw_sgg["region"] = raw_sgg["sigungu"].str.split().str[0]
    sgg = raw_sgg.groupby(["sido", "region"], as_index=False)["pop"].sum()
    n_gu = int(raw_sgg["sigungu"].str.contains(" ").sum())
    if sgg["pop"].sum() != raw_sgg["pop"].sum():
        sys.exit("[중단] 일반구 합산 후 인구 총합 불일치")
    print(f"지역 단위: 기초자치단체 {len(sgg)}개 (일반구 {n_gu}개를 모시로 합산, 인구 총합 보존 확인)")

    region_keys = set(zip(sgg["sido"], sgg["region"]))
    matched = ph["dutyAddr"].map(lambda a: match_region(a, region_keys))
    n_unmatched = matched.isna().sum()
    rate = n_unmatched / len(ph)
    print(f"시군구 매핑: 성공 {len(ph) - n_unmatched}건 / 실패 {n_unmatched}건 ({rate:.2%})")
    if n_unmatched:
        print("  실패 표본:")
        print(ph.loc[matched.isna(), "dutyAddr"].head(10).to_string(index=False))
    if rate > 0.01:
        sys.exit("[중단] 매핑 실패율 1% 초과 — 파싱 규칙 보강 필요")

    hcols = [f"h{h:03d}" for h in range(168)]
    holcols = [f"hol{h:02d}" for h in range(24)]
    week = grid[hcols].values  # (n, 168) bool
    ok = matched.notna().values
    keys = pd.DataFrame(matched[ok].tolist(), columns=["sido", "region"])
    counts = pd.DataFrame(np.hstack([week[ok], grid[holcols].values[ok]]),
                          columns=hcols + holcols)
    counts[["sido", "region"]] = keys.values
    agg = counts.groupby(["sido", "region"], as_index=False)[hcols + holcols].sum()
    n_ph = counts.groupby(["sido", "region"], as_index=False).size().rename(columns={"size": "n_pharmacy"})
    agg = agg.merge(n_ph, on=["sido", "region"])

    out = sgg.merge(agg, on=["sido", "region"], how="left")
    empty = out["n_pharmacy"].isna().sum()
    if empty:
        print(f"약국이 한 곳도 매핑되지 않은 지역: {empty}개 (영업 수 0으로 처리)")
        print(out.loc[out["n_pharmacy"].isna(), ["sido", "region", "pop"]].to_string(index=False))
    out[hcols + holcols] = out[hcols + holcols].fillna(0).astype(int)
    out["n_pharmacy"] = out["n_pharmacy"].fillna(0).astype(int)
    out = out.rename(columns={c: f"c{c[1:]}" for c in hcols})
    out = out.rename(columns={c: f"ch{c[3:]}" for c in holcols})

    # ------------------------------------------------------------ 검산
    ccols = [f"c{h:03d}" for h in range(168)]
    national_from_regions = out[ccols].sum().values
    national_direct = week[ok].sum(axis=0)
    if not (national_from_regions == national_direct).all():
        sys.exit("[중단] 검산 불일치: 지역 합 != 전국 슬롯별 영업 수")
    print("검산: 전 168슬롯에서 지역 합 = 전국 영업 수 일치")
    mon10, mon03 = national_direct[10], national_direct[3]
    print(f"참고(매핑분 기준): 월 10시 {mon10}곳 / 월 03시 {mon03}곳")

    dst = DATA_PROCESSED / "access_grid.parquet"
    out.to_parquet(dst, index=False)
    print(f"[저장] {dst} ({len(out)}개 시군구 × {len(out.columns)}컬럼)")


if __name__ == "__main__":
    main()
