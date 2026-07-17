# -*- coding: utf-8 -*-
"""검산 2차: 기획서 인용 수치 전수 재계산·대조 (독립 구현).

2026-07-08 검토(F4) 반영: 이전 버전은 검증 대상(04·05)의 산출물을 재사용해
같은 버그를 통과시켰다. 이 버전은 04를 import하지 않고 **별도 파서·별도
슬롯 판정식(구간 교차)**으로 pharmacy.parquet 원문에서 168h 그리드 전체를
재구성해 hours_grid.parquet 와 전수(25,229×168) 대조한 뒤, 그 독립 그리드로
기획서 수치를 재산출해 기대값과 대조한다. 불일치 시 종료코드 1.

실행: .venv/Scripts/python scripts/99_verify.py
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pandas as pd

from utils import DATA_PROCESSED, TABLES_DIR

failures = []


def check(name, actual, expect, tol=0.0):
    ok = (abs(actual - expect) <= tol) if isinstance(expect, (int, float)) else actual == expect
    print(f"  {'PASS' if ok else 'FAIL'}  {name}: 기대 {expect} / 재계산 {actual}")
    if not ok:
        failures.append(name)


# ---------------------------------------------------------------- 독립 구현
def parse_min_indep(v):
    """04와 별도 구현한 HHMM 파서 (규칙 동일: mm<60, hh<30)."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    t = re.sub(r"\D", "", str(v))
    if not t or len(t) > 4:
        return None
    t = t.zfill(4)
    hh, mm = int(t[:2]), int(t[2:])
    if mm > 59 or hh > 29:
        return None
    return hh * 60 + mm


def build_grid_independent(ph):
    """구간 교차 판정식으로 168h 그리드 재구성 (04의 floor-div 방식과 다른 경로).

    슬롯 h 영업 ⟺ 개점 < (h+1)*60 이고 마감 > h*60  (자정 넘김은 +1440 후 판정,
    스팬>20h·시작=종료 무효 — 04와 동일 규칙, 다른 코드)
    """
    n = len(ph)
    grid = np.zeros((n, 168), dtype=bool)
    hs = np.arange(48)  # 당일 0시 기준 최대 2일치 슬롯
    for d in range(1, 8):
        o = ph[f"dutyTime{d}s"].map(parse_min_indep).astype("float")
        c = ph[f"dutyTime{d}c"].map(parse_min_indep).astype("float")
        o, c = o.values, c.values
        overnight = c < o
        c2 = c + 1440 * overnight
        valid = (~np.isnan(o)) & (~np.isnan(c)) & (o != c) & ~(overnight & (c2 - o > 1200))
        ov, cv = o[valid], c2[valid]
        openmat = (ov[:, None] < (hs + 1) * 60) & (cv[:, None] > hs * 60)  # (m,48)
        base = (d - 1) * 24
        cols = (base + hs) % 168
        rows = np.where(valid)[0]
        for j, col in enumerate(cols):
            grid[rows[openmat[:, j]], col] = True
    return grid


ph = pd.read_parquet(DATA_PROCESSED / "pharmacy.parquet")
em = pd.read_parquet(DATA_PROCESSED / "emergency.parquet")
grid_saved = pd.read_parquet(DATA_PROCESSED / "hours_grid.parquet")
ag = pd.read_parquet(DATA_PROCESSED / "access_grid.parquet")
dong = pd.read_parquet(DATA_PROCESSED / "population_dong.parquet")

print("=== 독립 그리드 재구성 대조 (04 미사용 별도 구현) ===")
assert (ph["hpid"].values == grid_saved["hpid"].values).all()
indep = build_grid_independent(ph)
saved = grid_saved[[f"h{h:03d}" for h in range(168)]].values
diff = int((indep != saved).sum())
check("독립 재구성 vs hours_grid 전수(25,229×168) 불일치 셀", diff, 0)

print("=== 기초 건수 ===")
check("약국 수", len(ph), 25_229)
check("응급의료기관 수", len(em), 534)
check("기초자치단체 수", len(ag), 229)
check("전국 인구", int(dong["pop"].sum()), 51_091_769)

print("=== 시간대 수치 (독립 그리드에서 재산출) ===")
nat = indep.sum(axis=0).reshape(7, 24)
check("평일 10시 평균 영업(24,846)", int(round(nat[:5, 10].mean())), 24_846)
night_hours = [22, 23, 0, 1, 2, 3, 4, 5]
check("심야 평균 영업(141)", int(round(nat[:, night_hours].mean())), 141)
check("'176곳 중 1곳' 배수", round(nat[:5, 10].mean() / nat[:, night_hours].mean()), 176, tol=1)
check("일요일 14시 영업(3,904)", int(nat[6, 14]), 3_904)
check("일요일 14시 비율(15.5%)", round(nat[6, 14] / len(ph) * 100, 1), 15.5, tol=0.05)
check("22시 평균(약 620)", int(round(nat[:, 22].mean())), 619, tol=1)
check("23시 평균(약 280)", int(round(nat[:, 23].mean())), 277, tol=1)

print("=== 지역 공백 수치 (독립 그리드 + 주소 매핑 재집계) ===")
import importlib

m05 = importlib.import_module("05_build_grid")
raw_sgg = pd.read_parquet(DATA_PROCESSED / "population_sigungu.parquet")
raw_sgg["region"] = raw_sgg["sigungu"].str.split().str[0]
region_keys = set(zip(raw_sgg["sido"], raw_sgg["region"]))
mk = ph["dutyAddr"].map(lambda a: m05.match_region(a, region_keys))
check("주소 매핑 실패", int(mk.isna().sum()), 0)
kdf = pd.DataFrame(mk.tolist(), columns=["sido", "region"])
kdf["idx"] = np.arange(len(kdf))
hod = np.arange(168) % 24
nmask = (hod >= 22) | (hod < 6)
pops = raw_sgg.groupby(["sido", "region"])["pop"].sum()
nz, k2pop, nongun = {}, 0, 0
for key, idxs in kdf.groupby(["sido", "region"])["idx"]:
    cnt = indep[idxs.values].sum(axis=0)
    nz[key] = int((cnt[nmask] == 0).sum())
# 약국 0곳 지역(그리드에 안 나타남)도 전 구간 공백
for key in pops.index:
    if key not in nz:
        nz[key] = 56
vals = np.array(list(nz.values()))
check("심야 공백 경험 지역(225)", int((vals > 0).sum()), 225)
check("심야 전 구간 0곳 지역(74)", int((vals == 56).sum()), 74)
full = [k for k, v in nz.items() if v == 56]
check("전 구간 공백 지역 인구 합(4,672,260)", int(pops.loc[full].sum()), 4_672_260)
check("그중 군 아닌 시·구(12)", sum(1 for _, r in full if not r.endswith("군")), 12)
check("원거리형 62개 군 인구 합(2,686,460)",
      int(pops.loc[[k for k in full if k[1].endswith("군")]].sum()), 2_686_460)
check("도시형 12개 시·구 인구 합(1,985,800)",
      int(pops.loc[[k for k in full if not k[1].endswith("군")]].sum()), 1_985_800)

print("=== 이중 공백·입지 (산출 테이블 대조) ===")
dg = pd.read_csv(TABLES_DIR / "double_gap_top.csv")
check("이중 공백 규칙: 전원 심야 56h", int((dg["심야공백h_56중"] == 56).sum()), len(dg))
check("이중 공백 1위 평창군", dg.iloc[0]["region"], "평창군")
check("평창 거리 29.0km", round(dg.iloc[0]["응급기관최근접km"], 1), 29.0, tol=0.05)
gr = pd.read_csv(TABLES_DIR / "gap_ranking.csv")
over20 = int(((gr["심야공백h_56중"] == 56) & (gr["응급기관최근접km"] > 20)).sum())
check("전 구간 공백 & 20km 초과(6)", over20, 6)
sites = pd.read_csv(TABLES_DIR / "site_candidates.csv")
check("입지 후보 행정동 수(30)", len(sites), 30)
check("후보 중 관내 약국 보유(26)", int((sites["행정동내약국수(주소기준)"] > 0).sum()), 26)

print("=== 품질 리포트 수치 ===")
qr = pd.read_csv(TABLES_DIR / "quality_report.csv")
qv = dict(zip(qr["지표"], qr["값"]))
qp = dict(zip(qr["지표"], qr["비율"]))
check("일요일 미등록 79.44%", qp["요일별 결측: 일(dutyTime7)"], "79.44%")
check("공휴일 미등록 75.60%", qp["요일별 결측: 공휴일(dutyTime8)"], "75.60%")
check("시작=종료 무효 44쌍", int(qv["쌍: 시작=종료(무효값)"]), 44)
check("자정넘김 오기입 23쌍", int(qv["쌍: 자정넘김 오기입(스팬>20h, 무효)"]), 23)

print()
if failures:
    sys.exit(f"[불일치 {len(failures)}건] {failures} — 초안 또는 산출 재점검 필요")
print("[검산 2차 통과] 독립 재구성 전수 일치 + 인용 수치 전 항목 일치")
