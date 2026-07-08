# -*- coding: utf-8 -*-
"""공통 유틸 모듈.

- API 키 로드 (.env / DATA_GO_KR_API_KEY)
- data.go.kr 오픈API 호출 래퍼: 로컬 캐시 + 호출 간 sleep + 지수 백오프 3회
- E-Gen(B552657) 계열 XML 응답 파서
- cp949 폴백 CSV 리더
- matplotlib 한글 폰트 설정 / 300dpi 그림 저장 헬퍼

모든 스크립트는 `from utils import ...` 로 사용한다 (scripts/ 안에서 실행).
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

# Windows 콘솔(cp949)에서 한글·특수문자 print 깨짐/오류 방지
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# ---------------------------------------------------------------- 경로 상수
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = PROJECT_ROOT / "data" / "raw"
DATA_PROCESSED = PROJECT_ROOT / "data" / "processed"
FIGURES_DIR = PROJECT_ROOT / "outputs" / "figures"
TABLES_DIR = PROJECT_ROOT / "outputs" / "tables"
DOCS_DIR = PROJECT_ROOT / "docs"

# ------------------------------------------------------------------ API 키
def load_api_key() -> str:
    """.env 에서 DATA_GO_KR_API_KEY 를 읽는다. 없으면 안내 후 종료.

    data.go.kr 는 'Encoding 키'(%로 URL 인코딩됨)와 'Decoding 키' 두 가지를
    보여준다. requests 의 params 가 알아서 인코딩하므로 Decoding 키를 써야
    한다. 사용자가 Encoding 키를 넣었으면 여기서 자동으로 디코딩한다.
    """
    from dotenv import load_dotenv
    import os

    load_dotenv(PROJECT_ROOT / ".env")
    key = os.getenv("DATA_GO_KR_API_KEY", "").strip()
    if not key or key == "여기에_발급받은_인증키":
        sys.exit(
            "[중단] .env 에 DATA_GO_KR_API_KEY 가 없습니다.\n"
            "  1) data.go.kr 활용신청 승인 확인\n"
            "  2) 프로젝트 루트의 .env.example 을 .env 로 복사 후 키 입력"
        )
    if "%" in key:  # Encoding 키가 들어온 경우 → 디코딩해서 사용
        key = urllib.parse.unquote(key)
    return key


# ------------------------------------------------------------- API 호출 래퍼
SLEEP_BETWEEN_CALLS = 0.35  # CLAUDE.md §6: 0.3초 이상
MAX_RETRIES = 3

# data.go.kr 게이트웨이 오류(XML: OpenAPI_ServiceResponse)의 주요 코드
_GATEWAY_ERR = re.compile(r"<returnAuthMsg>([^<]+)</returnAuthMsg>")


def _cache_path(cache_name: str) -> Path:
    return DATA_RAW / f"{cache_name}.xml"


def api_get(url: str, params: dict, cache_name: str, refresh: bool = False) -> str:
    """GET 호출 후 응답 원문(text)을 반환. data/raw/<cache_name>.xml 에 캐시.

    - 캐시가 있고 refresh=False 면 네트워크 호출 없이 캐시를 반환
    - 실패(HTTP 오류·게이트웨이 오류·타임아웃)는 지수 백오프로 3회 재시도
    - 성공 판정된 응답만 캐시에 저장 (실패 응답으로 캐시 오염 방지)
    """
    cache = _cache_path(cache_name)
    if cache.exists() and not refresh:
        return cache.read_text(encoding="utf-8")

    key = str(params.get("serviceKey", ""))

    def _mask(s):  # 오류 출력에 인증키가 노출되지 않도록 마스킹
        return s.replace(key, key[:6] + "***") if key else s

    last_err = None
    for attempt in range(MAX_RETRIES):
        if attempt > 0:
            wait = 2 ** attempt  # 2, 4초
            print(f"  재시도 {attempt}/{MAX_RETRIES - 1} ({wait}초 대기)... 원인: {last_err}")
            time.sleep(wait)
        try:
            resp = requests.get(url, params=params, timeout=30)
            if resp.status_code == 401:
                # 게이트웨이가 키 자체를 거부 — 재시도 무의미, 즉시 안내 후 중단
                sys.exit(
                    "[중단] 401 Unauthorized — data.go.kr 게이트웨이가 인증키를 거부했습니다.\n"
                    "  재시도로 해결되지 않는 오류입니다. 아래를 순서대로 확인하세요:\n"
                    "  1) data.go.kr 마이페이지 > 개인 > 활용신청 현황에서 이 API가 '승인' 상태인지\n"
                    "     (인증키 발급만으로는 부족하며, API마다 개별 활용신청이 필요)\n"
                    "  2) 신청·승인 직후라면 게이트웨이 반영까지 보통 30분~1시간 소요 → 기다렸다 재실행\n"
                    "  3) 마이페이지에 Encoding/Decoding 키가 둘 다 있으면 다른 쪽 키로 교체"
                )
            resp.raise_for_status()
            text = resp.text
            m = _GATEWAY_ERR.search(text)
            if m:
                msg = m.group(1).strip()
                # 키 미등록·미승인은 재시도해도 소용없으므로 즉시 중단
                if "SERVICE_KEY" in msg or "REGISTERED" in msg:
                    sys.exit(
                        f"[중단] data.go.kr 인증 오류: {msg}\n"
                        "  활용신청 승인 여부와 .env 의 키 값을 확인하세요."
                    )
                last_err = f"게이트웨이 오류: {msg}"
                continue
            # 서비스 레벨 오류(resultCode != 00)는 캐시하지 않고 재시도 (캐시 오염 방지)
            rc = re.search(r"<resultCode>\s*([^<]+?)\s*</resultCode>", text)
            if rc and rc.group(1) != "00":
                last_err = f"서비스 오류: resultCode={rc.group(1)}"
                continue
            DATA_RAW.mkdir(parents=True, exist_ok=True)
            cache.write_text(text, encoding="utf-8")
            time.sleep(SLEEP_BETWEEN_CALLS)
            return text
        except requests.RequestException as e:
            body = ""
            if getattr(e, "response", None) is not None:
                body = " / 응답: " + (e.response.text or "").strip()[:200]
            last_err = _mask(repr(e) + body)
    raise RuntimeError(f"API 호출 {MAX_RETRIES}회 모두 실패: {url} — {last_err}")


def parse_egen_xml(text: str):
    """E-Gen(B552657) 계열 XML 응답 파싱.

    반환: (items, total_count)
      items: [{태그명: 값, ...}, ...]  — item 요소들의 자식 태그를 그대로 dict화
      total_count: <totalCount> 값(int), 없으면 None
    resultCode 가 '00' 이 아니면 RuntimeError.
    """
    root = ET.fromstring(text)
    result_code = root.findtext(".//resultCode")
    result_msg = root.findtext(".//resultMsg")
    if result_code is not None and result_code != "00":
        raise RuntimeError(f"API resultCode={result_code} resultMsg={result_msg}")
    total = root.findtext(".//totalCount")
    items = [
        {child.tag: (child.text or "").strip() for child in item}
        for item in root.iter("item")
    ]
    return items, (int(total) if total is not None else None)


# ------------------------------------------------------------- CSV 리더
def read_csv_kr(path, **kwargs):
    """utf-8(-sig) 로 읽고 실패하면 cp949 로 폴백하는 CSV 리더."""
    import pandas as pd

    for enc in ("utf-8-sig", "utf-8", "cp949"):
        try:
            return pd.read_csv(path, encoding=enc, **kwargs)
        except UnicodeDecodeError:
            continue
    raise UnicodeDecodeError("all", b"", 0, 1, f"utf-8/cp949 모두 실패: {path}")


# ------------------------------------------------------- matplotlib 한글
def setup_korean_font():
    """matplotlib 한글 폰트 설정 (Windows: Malgun Gothic 우선)."""
    import matplotlib
    from matplotlib import font_manager, rcParams

    candidates = ["Malgun Gothic", "NanumGothic", "AppleGothic"]
    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in candidates:
        if name in available:
            rcParams["font.family"] = name
            break
    else:
        print("[경고] 한글 폰트를 찾지 못했습니다. 그림의 한글이 깨질 수 있습니다.")
    rcParams["axes.unicode_minus"] = False  # 마이너스 기호 깨짐 방지


def save_fig(fig, filename: str):
    """outputs/figures/ 에 300dpi PNG 저장."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    out = FIGURES_DIR / filename
    fig.savefig(out, dpi=300, bbox_inches="tight")
    print(f"[그림 저장] {out}")
    return out


def save_map(folium_map, filename: str):
    """folium 지도를 outputs/figures/ 에 HTML 저장 (기획서 삽입용 PNG 캡처는 수동)."""
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    out = FIGURES_DIR / filename
    folium_map.save(str(out))
    print(f"[지도 저장] {out}")
    return out
