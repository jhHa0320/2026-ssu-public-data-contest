# -*- coding: utf-8 -*-
"""fig4: 심야 약국 공백 단계구분도 (PLAN.md P3 마지막 그림).

경계: 통계청 SGIS 오픈API (사용자 승인 2026-07-07, 인증키는 .env의
SGIS_SERVICE_ID / SGIS_SECURITY_KEY). 좌표계는 SGIS 기본 UTM-K(EPSG:5179,
미터 단위) — 정적 지도라 재투영 없이 등축 플롯(§6 좌표계 규칙: 상이 시 기록).
경계 연도는 BOUNDARY_YEAR 상수. 원응답은 data/raw/에 JSON 캐시.

값: gap_ranking.csv 의 '심야공백h_56중' (주 56시간 중 약국 0곳 시간).
SGIS 시군구 폴리곤(일반구 포함)에 기초자치단체 값을 매핑(일반구는 모시 값).

실행: .venv/Scripts/python scripts/08_choropleth.py [--refresh]
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.collections import PatchCollection
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Polygon as MplPolygon

from utils import DATA_RAW, TABLES_DIR, save_fig, setup_korean_font

BOUNDARY_YEAR = 2024
AUTH_URL = "https://sgisapi.kostat.go.kr/OpenAPI3/auth/authentication.json"
BND_URL = "https://sgisapi.kostat.go.kr/OpenAPI3/boundary/hadmarea.geojson"

SEQ_BLUE = ["#fcfcfb", "#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5",
            "#256abf", "#184f95", "#0d366b"]
INK, INK2, MUTED, GRID = "#0b0b0b", "#52514e", "#898781", "#e1e0d9"
SURFACE = "#fcfcfb"
SOURCE = ("자료: 국립중앙의료원 전국 약국 정보 조회 서비스(2026-07 수집), "
          "행정안전부 주민등록 인구통계(2026-06-30) / 경계: 통계청 SGIS(2024)")

N_LABEL = 5  # 이중 공백 상위 라벨 수


def get_token():
    import requests
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    sid = os.getenv("SGIS_SERVICE_ID", "").strip()
    key = os.getenv("SGIS_SECURITY_KEY", "").strip()
    if not (sid and key):
        sys.exit("[중단] .env 에 SGIS_SERVICE_ID / SGIS_SECURITY_KEY 가 없습니다.")
    j = requests.get(AUTH_URL, params={"consumer_key": sid, "consumer_secret": key},
                     timeout=30).json()
    if str(j.get("errCd")) != "0":
        sys.exit(f"[중단] SGIS 인증 실패: {j.get('errCd')} {j.get('errMsg')}")
    return j["result"]["accessToken"]


def fetch_geojson(token, params, cache_name, refresh):
    """SGIS geojson 호출 + data/raw/ JSON 캐시."""
    import requests

    cache = DATA_RAW / f"{cache_name}.json"
    if cache.exists() and not refresh:
        return json.loads(cache.read_text(encoding="utf-8"))
    r = requests.get(BND_URL, params={"accessToken": token, **params}, timeout=120)
    r.raise_for_status()
    g = r.json()
    if "features" not in g:
        sys.exit(f"[중단] SGIS 경계 응답 이상({cache_name}): {str(g)[:200]}")
    DATA_RAW.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(g, ensure_ascii=False), encoding="utf-8")
    time.sleep(0.35)
    return g


def polygons_of(feature):
    """GeoJSON geometry → 외곽 링 좌표 배열 목록 (내부 구멍은 지도 축척상 무시)."""
    geom = feature["geometry"]
    if geom["type"] == "Polygon":
        return [np.asarray(geom["coordinates"][0])]
    if geom["type"] == "MultiPolygon":
        return [np.asarray(poly[0]) for poly in geom["coordinates"]]
    return []


def main():
    refresh = "--refresh" in sys.argv
    setup_korean_font()
    plt.rcParams["figure.facecolor"] = SURFACE

    token = get_token()
    sido_g = fetch_geojson(token, {"year": BOUNDARY_YEAR, "low_search": "1"},
                           "sgis_sido", refresh)
    print(f"시도 경계 {len(sido_g['features'])}개")

    features = []
    for sf in sido_g["features"]:
        cd, nm = sf["properties"]["adm_cd"], sf["properties"]["adm_nm"]
        g = fetch_geojson(token, {"year": BOUNDARY_YEAR, "adm_cd": cd, "low_search": "1"},
                          f"sgis_sgg_{cd}", refresh)
        if len(g["features"]) == 0:  # 하위 없음(세종) → 시도 폴리곤 자체 사용
            features.append(sf)
        else:
            features.extend(g["features"])
        print(f"  {nm}: 시군구 {len(g['features'])}개")
    print(f"시군구 폴리곤 총 {len(features)}개")

    rank = pd.read_csv(TABLES_DIR / "gap_ranking.csv")
    val = {(r.sido, r.region): r.심야공백h_56중 for r in rank.itertuples()}
    dg = pd.read_csv(TABLES_DIR / "double_gap_top.csv").head(N_LABEL)
    dg_keys = set(zip(dg["sido"], dg["region"]))

    patches, values, unmatched = [], [], []
    labels = {}  # (sido, region) → (x, y)
    for f in features:
        toks = f["properties"]["adm_nm"].split()
        if toks[0] == "세종특별자치시":  # SGIS 하위 명칭 '세종시' → 단일 지역
            key = ("세종특별자치시", "세종특별자치시")
        else:
            key = (toks[0], toks[1] if len(toks) > 1 else toks[0])
        v = val.get(key)
        if v is None:
            unmatched.append(f["properties"]["adm_nm"])
            continue
        for ring in polygons_of(f):
            patches.append(MplPolygon(ring, closed=True))
            values.append(v)
        if key in dg_keys and key not in labels:
            labels[key] = (float(f["properties"]["x"]), float(f["properties"]["y"]))

    if unmatched:
        print(f"[경고] 값 미매칭 폴리곤 {len(unmatched)}개: {unmatched[:10]}")
    if len(unmatched) > 5:
        sys.exit("[중단] 미매칭 과다 — 명칭 매핑 점검 필요")

    import matplotlib.patheffects as pe
    from matplotlib.colors import BoundaryNorm, ListedColormap

    # 연속 스케일은 전국 대부분이 상단 포화되어 변별이 죽음(2026-07-08 검토)
    # → 이산 4구간: 0 / 1~28(절반 미만) / 29~55(절반 이상) / 56(전 구간 공백)
    bins = [0, 1, 29, 56, 57]
    cmap = ListedColormap([SEQ_BLUE[1], SEQ_BLUE[3], SEQ_BLUE[5], SEQ_BLUE[7]])
    norm = BoundaryNorm(bins, cmap.N)
    fig, ax = plt.subplots(figsize=(8.2, 8.2))
    coll = PatchCollection(patches, cmap=cmap, norm=norm, edgecolor=SURFACE, linewidth=0.4)
    coll.set_array(np.array(values))
    ax.add_collection(coll)
    # 데이터 경계에 맞춰 축 고정(하단 여백 제거)
    allxy = np.vstack([p.get_xy() for p in patches])
    mx, my = allxy[:, 0], allxy[:, 1]
    pad = 20_000  # m
    ax.set_xlim(mx.min() - pad, mx.max() + pad)
    ax.set_ylim(my.min() - pad, my.max() + pad)
    ax.set_aspect("equal")
    ax.axis("off")
    # 라벨: 지도 중심선 기준 바깥쪽으로 빼고 흰 테두리로 가독성 확보
    cx = (mx.min() + mx.max()) / 2
    halo = [pe.withStroke(linewidth=2.5, foreground=SURFACE)]
    items = sorted(labels.items(), key=lambda kv: kv[1][1])  # y 순 정렬(겹침 완화)
    for i, ((sido, region), (x, y)) in enumerate(items):
        right = x > cx
        dx = 55 if right else -55
        dy = 18 * ((i % 3) - 1)  # -18/0/+18pt 지그재그
        ax.annotate(region, (x, y), xytext=(dx, dy), textcoords="offset points",
                    fontsize=9.5, color=INK, ha="left" if right else "right",
                    va="center", path_effects=halo,
                    arrowprops=dict(arrowstyle="-", color=INK2, lw=0.7,
                                    shrinkA=1, shrinkB=3))
    cb = fig.colorbar(coll, ax=ax, shrink=0.55, pad=0.02, ticks=[0.5, 15, 42.5, 56.5],
                      label="심야 공백 시간 (주 56시간 중)")
    cb.ax.set_yticklabels(["0시간", "1~28시간", "29~55시간", "56시간\n(전 구간 공백)"])
    cb.outline.set_visible(False)
    cb.ax.tick_params(colors=MUTED, labelsize=8)
    ax.set_title("심야 약국 공백 단계구분도 — 기초자치단체별 주당 공백 시간",
                 fontsize=13, color=INK, loc="left", pad=10)
    add = fig.text(0.02, 0.012, SOURCE, fontsize=7, color=MUTED, ha="left")
    save_fig(fig, "fig4_choropleth.png")
    plt.close(fig)
    print(f"[검산] 폴리곤 {len(patches)}개 채색, 값 범위 {min(values)}~{max(values)}h, "
          f"라벨 {len(labels)}개")


if __name__ == "__main__":
    main()
