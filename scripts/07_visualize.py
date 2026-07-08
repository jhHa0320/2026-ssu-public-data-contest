# -*- coding: utf-8 -*-
"""기획서 삽입용 시각화 (PLAN.md P3) — 경계 데이터 불필요분 3장.

출력(outputs/figures/, 300dpi PNG):
  fig1_gap_heatmap.png   — 요일×시간대 '영업 약국 0곳' 지역 수 히트맵
  fig2_national_curve.png— 시간대별 전국 영업 약국 수 곡선(평일/토/일)
  fig3_double_gap.png    — 심야 공백 × 응급의료기관 거리 산점도(이중 공백)
※ fig4 단계구분도는 SGIS 경계 확보 후 08_choropleth.py 에서 생성

색: dataviz 검증 팔레트 — 시퀀셜 블루 램프(히트맵), 카테고리 슬롯 1·2·3(곡선).
모든 그림에 출처 캡션 포함.

실행: .venv/Scripts/python scripts/07_visualize.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.colors import LinearSegmentedColormap

from utils import DATA_PROCESSED, save_fig, setup_korean_font

# dataviz 검증 팔레트 (라이트 모드)
SEQ_BLUE = ["#fcfcfb", "#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5",
            "#256abf", "#184f95", "#0d366b"]  # surface → 700
CAT = {"1": "#2a78d6", "2": "#1baf7a", "3": "#eda100"}
INK, INK2, MUTED, GRID = "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
SURFACE = "#fcfcfb"
SOURCE = ("자료: 국립중앙의료원 전국 약국 정보 조회 서비스(2026-07 수집), "
          "행정안전부 주민등록 인구통계(2026-06-30 기준)")

DAY_LABELS = ["월", "화", "수", "목", "금", "토", "일"]


def style_axes(ax):
    ax.set_facecolor(SURFACE)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)


def add_source(fig):
    fig.text(0.01, 0.005, SOURCE, fontsize=7, color=MUTED, ha="left")


def main():
    setup_korean_font()
    plt.rcParams["figure.facecolor"] = SURFACE

    ag = pd.read_parquet(DATA_PROCESSED / "access_grid.parquet")
    ccols = [f"c{h:03d}" for h in range(168)]
    counts = ag[ccols].values.astype(int)  # (229, 168)
    R = len(ag)

    # ---------------------------------------------- fig1: 공백 지역 히트맵
    zero_regions = (counts == 0).sum(axis=0).reshape(7, 24)  # 요일×시간
    cmap = LinearSegmentedColormap.from_list("seqblue", SEQ_BLUE)
    fig, ax = plt.subplots(figsize=(10, 3.6))
    im = ax.imshow(zero_regions, aspect="auto", cmap=cmap, vmin=0, vmax=R)
    ax.set_xticks(range(0, 24, 2), [f"{h}시" for h in range(0, 24, 2)])
    ax.set_yticks(range(7), DAY_LABELS)
    style_axes(ax)
    ax.spines[:].set_visible(False)
    # 셀 사이 2px 스페이서 효과: minor grid를 표면색으로
    ax.set_xticks(np.arange(-0.5, 24, 1), minor=True)
    ax.set_yticks(np.arange(-0.5, 7, 1), minor=True)
    ax.grid(which="minor", color=SURFACE, linewidth=1.5)
    ax.tick_params(which="minor", length=0)
    # 심야(22~06시) 구간 테두리 — 본문 정의와 시각적 일치
    from matplotlib.patches import Rectangle
    for x0, w in [(-0.5, 6), (21.5, 2)]:  # 0~5시, 22~23시
        ax.add_patch(Rectangle((x0, -0.5), w, 7, fill=False,
                               edgecolor=INK, linewidth=1.3))
    cb = fig.colorbar(im, ax=ax, label="약국 0곳 지역 수")
    cb.outline.set_visible(False)
    cb.ax.tick_params(colors=MUTED, labelsize=8)
    ax.set_title("요일·시간대별 '영업 약국 0곳' 지역 수 — 심야·일요일에 공백 집중",
                 fontsize=12, color=INK, loc="left", pad=12)
    add_source(fig)
    fig.tight_layout(rect=[0, 0.03, 1, 1])
    save_fig(fig, "fig1_gap_heatmap.png")
    plt.close(fig)

    # ---------------------------------------------- fig2: 시간대별 전국 곡선
    nat = counts.sum(axis=0).reshape(7, 24)
    weekday, sat, sun = nat[:5].mean(axis=0), nat[5], nat[6]
    fig, ax = plt.subplots(figsize=(9, 4.6))
    hours = np.arange(24)
    ax.axvspan(-0.5, 6, color=GRID, alpha=0.35, zorder=0)  # 심야 음영
    ax.axvspan(22, 23.5, color=GRID, alpha=0.35, zorder=0)
    series = [("평일 평균", weekday, CAT["1"]), ("토요일", sat, CAT["2"]), ("일요일", sun, CAT["3"])]
    for name, y, color in series:
        ax.plot(hours, y, color=color, linewidth=2, label=name)
        ax.annotate(name, (hours[13], y[13]), xytext=(0, 6), textcoords="offset points",
                    fontsize=9, color=INK2, ha="center")
    style_axes(ax)
    ax.grid(axis="y", color=GRID, linewidth=0.7)
    ax.set_xticks(range(0, 24, 2), [f"{h}시" for h in range(0, 24, 2)])
    ax.set_ylim(0, None)
    ax.set_ylabel("영업 중 약국 수 (전국)", fontsize=9, color=INK2)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK2, loc="upper right")
    # 핵심 수치 직접 라벨: 평일 10시 vs 새벽 3시
    ax.annotate(f"평일 10시 {weekday[10]:,.0f}곳", (10, weekday[10]),
                xytext=(12, -14), textcoords="offset points", fontsize=9, color=INK)
    night = int(round(nat[:, [22, 23, 0, 1, 2, 3, 4, 5]].mean()))
    ax.annotate(f"심야(22~06시) 평균 {night}곳", (3, 600), fontsize=9, color=INK,
                xytext=(0, 10), textcoords="offset points")
    ax.set_title("시간대별 전국 영업 약국 수 — 심야에는 주간의 1% 미만",
                 fontsize=12, color=INK, loc="left", pad=12)
    add_source(fig)
    fig.tight_layout(rect=[0, 0.03, 1, 1])
    save_fig(fig, "fig2_national_curve.png")
    plt.close(fig)

    # ---------------------------------------------- fig3: 이중 공백 산점도
    hour_of_day = np.arange(168) % 24
    night_mask = (hour_of_day >= 22) | (hour_of_day < 6)
    night_zero = (counts[:, night_mask] == 0).sum(axis=1)
    dg = pd.read_csv(Path(DATA_PROCESSED).parent.parent / "outputs" / "tables" / "double_gap_top.csv")
    gr = pd.read_csv(Path(DATA_PROCESSED).parent.parent / "outputs" / "tables" / "gap_ranking.csv")
    fig, ax = plt.subplots(figsize=(9, 5.2))
    # x=56에 점이 기둥으로 겹침 → 결정적 지터(시드 고정)로 분산
    rng = np.random.default_rng(42)
    jx = gr["심야공백h_56중"] + rng.uniform(-0.35, 0.35, len(gr))
    ax.scatter(jx, gr["응급기관최근접km"], s=26, color=MUTED,
               alpha=0.45, linewidths=0, label="기초자치단체 (229개)")
    ax.axhline(20, color=INK2, linewidth=0.8, linestyle=(0, (4, 3)))
    ax.annotate("20km", (0.5, 20), xytext=(0, 4), textcoords="offset points",
                fontsize=8, color=INK2)
    top = gr.merge(dg[["sido", "region"]], on=["sido", "region"])
    ax.scatter(top["심야공백h_56중"], top["응급기관최근접km"], s=54, color=CAT["1"],
               linewidths=1.2, edgecolors=SURFACE,
               label="이중 공백 상위 10 (심야 전 구간 공백 ∩ 원거리)")
    # 라벨 겹침 방지: x가 비슷한 점들끼리 묶어 세로로 최소 간격 확보 후
    # 왼쪽에 배치하고 가는 연결선으로 잇는다
    top = top.sort_values("응급기관최근접km").reset_index(drop=True)
    top["_grp"] = (top["심야공백h_56중"] // 6).astype(int)
    MIN_GAP = 1.15  # km (데이터 좌표 기준 라벨 세로 간격)
    label_y = top["응급기관최근접km"].astype(float).copy()
    for g in top["_grp"].unique():
        idx = top.index[top["_grp"] == g]
        prev = -np.inf
        for i in idx:
            label_y[i] = max(label_y[i], prev + MIN_GAP)
            prev = label_y[i]
    for r, ly in zip(top.itertuples(), label_y):
        ax.annotate(r.region, (r.심야공백h_56중, r.응급기관최근접km),
                    xytext=(r.심야공백h_56중 - 1.5, ly), textcoords="data",
                    fontsize=8.5, color=INK, ha="right", va="center",
                    arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.6,
                                    shrinkA=1, shrinkB=2))
    style_axes(ax)
    ax.grid(color=GRID, linewidth=0.7)
    ax.set_xlabel("심야(22~06시) 공백 시간 (주 56시간 중 약국 0곳인 시간)", fontsize=9, color=INK2)
    ax.set_ylabel("최근접 응급의료기관 직선거리 (km)", fontsize=9, color=INK2)
    ax.legend(frameon=False, fontsize=9, labelcolor=INK2, loc="upper left")
    ax.set_title("이중 공백 지역 — 심야 약국 공백 + 응급의료기관 원거리",
                 fontsize=12, color=INK, loc="left", pad=12)
    add_source(fig)
    fig.tight_layout(rect=[0, 0.03, 1, 1])
    save_fig(fig, "fig3_double_gap.png")
    plt.close(fig)

    print("\n[완료] 그림 3장 생성 (fig4 단계구분도는 SGIS 키 확보 후)")


if __name__ == "__main__":
    main()
