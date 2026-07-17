# -*- coding: utf-8 -*-
"""'주간 기준 = 평일 10시' 선택 근거 검산.

기획서·evidence_map.md 에서 심야 대비 기준으로 쓰는 '주간(평일 10시)'이
실제로 168시간 중 전국 영업 약국 수가 최대인 시간대인지 전수 확인한다.

확인 항목:
  1. 168개 슬롯 전체에서 영업 약국 수 최대 슬롯(들) — 평일 10시대인가
  2. 상위 10개 슬롯 나열
  3. 평일(월~금) 시각별 평균 — 10시가 최대에 근접(1% 이내)하는가
  4. 요일별 10시 영업 수 — 주말을 '주간' 기준에서 뺀 이유의 근거

입력: data/processed/hours_grid.parquet (약국×168h 불리언, 04 산출)
실행: .venv/Scripts/python scripts/96_check_daytime_peak.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import numpy as np
import pandas as pd

from utils import DATA_PROCESSED

DAYS = ["월", "화", "수", "목", "금", "토", "일"]


def main():
    grid = pd.read_parquet(DATA_PROCESSED / "hours_grid.parquet")
    mat = grid[[f"h{h:03d}" for h in range(168)]].values.astype(int)  # (P,168)
    nat = mat.sum(axis=0)  # 슬롯별 전국 영업 약국 수
    by = nat.reshape(7, 24)  # (요일, 시각)
    print(f"약국 {len(grid):,}곳 × 168슬롯 전수 집계")

    # 1. 전체 최대 슬롯
    peak = int(nat.max())
    peak_slots = [(DAYS[s // 24], s % 24, int(nat[s])) for s in np.where(nat == peak)[0]]
    print(f"\n[1] 168슬롯 중 최대 영업: {peak:,}곳")
    for d, h, v in peak_slots:
        print(f"    {d} {h:02d}시 = {v:,}곳")

    # 2. 상위 10개 슬롯
    print("\n[2] 영업 약국 수 상위 10개 슬롯")
    for s in np.argsort(nat)[::-1][:10]:
        print(f"    {DAYS[s // 24]} {s % 24:02d}시  {nat[s]:>7,}곳")

    # 3. 평일 시각별 평균 — 시각 기준 최대 확인
    wd = by[:5].mean(axis=0)  # (24,)
    top_h = int(wd.argmax())
    print(f"\n[3] 평일(월~금) 시각별 평균 상위 5")
    for h in np.argsort(wd)[::-1][:5]:
        print(f"    {h:02d}시  {wd[h]:>9,.1f}곳")
    print(f"    → 평일 평균 최대 시각: {top_h}시 ({wd[top_h]:,.1f}곳)"
          f" / 기획서 기준값 10시 ({wd[10]:,.1f}곳)")

    # 4. 요일별 10시 — 주말 제외 근거
    print(f"\n[4] 요일별 10시 영업 약국 수 (주말을 '주간' 기준에서 뺀 이유)")
    for d in range(7):
        pct = by[d, 10] / len(grid) * 100
        print(f"    {DAYS[d]} 10시  {by[d, 10]:>7,}곳 ({pct:4.1f}%)")

    # 판정 — 기획서 문구는 '최대에 근접하는 시각'(최대와의 동일성이 아님)
    print("\n=== 판정 ===")
    ratio = wd[10] / wd.max() * 100
    if ratio < 99.0:
        print(f"[불일치] 평일 10시 평균({wd[10]:,.1f}곳)이 최대({top_h}시 {wd.max():,.1f}곳)의"
              f" {ratio:.1f}%에 그침 — '최대에 근접' 서술 재검토 필요")
        sys.exit(1)
    print(f"평일 평균 최대는 {top_h}시({wd.max():,.1f}곳), 10시는 그 {ratio:.1f}%({wd[10]:,.1f}곳)"
          " → '최대에 근접하는 시각' 서술 성립")
    if not all(d in DAYS[:5] for d, _, _ in peak_slots):
        print("[불일치] 전체 최대 슬롯에 주말 포함 — 확인 필요")
        sys.exit(1)
    print(f"토·일 10시는 평일 10시의 {by[5,10]/wd[10]*100:.0f}%·{by[6,10]/wd[10]*100:.0f}%"
          " 수준 → 주말 포함 시 '정상 접근성 기준선'이 하향 왜곡됨")


if __name__ == "__main__":
    main()
