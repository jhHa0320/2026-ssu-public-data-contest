# -*- coding: utf-8 -*-
"""스모크 테스트: API 키 로드 + 약국·응급의료기관 API 각 1페이지 호출.

목적 (PLAN.md P0):
  1) .env 키가 실제로 동작하는지 확인
  2) 약국 응답의 실제 필드명(특히 영업시간 dutyTime 계열)을 응답에서 확인
     — 추측 금지 원칙에 따라, 여기서 확인된 필드명만 이후 스크립트에서 사용
  3) 확인된 필드명을 docs/progress.md 에 자동 기록

실행: python scripts/00_smoke_test.py [--refresh]
  --refresh: data/raw/ 캐시를 무시하고 강제 재호출
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import DOCS_DIR, api_get, load_api_key, parse_egen_xml

PHARMACY_URL = (
    "http://apis.data.go.kr/B552657/ErmctInsttInfoInqireService"
    "/getParmacyListInfoInqire"
)
EMERGENCY_BASE = "http://apis.data.go.kr/B552657/ErmctInfoInqireService"
# CLAUDE.md §4: 목록/위치/기본정보 오퍼레이션 사용. 정확한 오퍼레이션명은
# 응답으로 확인한다 — 후보를 순서대로 호출해 성공한 것을 기록.
EMERGENCY_OP_CANDIDATES = ["getEgytListInfoInqire", "getEgytBassInfoInqire"]

MARK_BEGIN = "<!-- SMOKE_RESULT_BEGIN -->"
MARK_END = "<!-- SMOKE_RESULT_END -->"


def show_samples(items, n=3):
    for i, item in enumerate(items[:n], 1):
        print(f"\n  --- 샘플 {i} ---")
        for k, v in item.items():
            print(f"    {k}: {v}")


def record_to_progress(lines):
    """docs/progress.md 의 자동 기록 블록을 갱신(중복 누적 방지)."""
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    progress = DOCS_DIR / "progress.md"
    block = "\n".join([MARK_BEGIN, "## 스모크 테스트 결과 (00_smoke_test.py 자동 기록)", *lines, MARK_END])
    text = progress.read_text(encoding="utf-8") if progress.exists() else ""
    if MARK_BEGIN in text:
        text = re.sub(
            re.escape(MARK_BEGIN) + r".*?" + re.escape(MARK_END),
            block, text, flags=re.DOTALL,
        )
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    progress.write_text(text, encoding="utf-8")
    print(f"\n[기록 완료] {progress}")


def main():
    refresh = "--refresh" in sys.argv
    key = load_api_key()
    record = []

    # ---------------------------------------------- 1) 약국 API
    print("=" * 60)
    print("[1/2] 약국 API 1페이지 호출:", PHARMACY_URL)
    text = api_get(
        PHARMACY_URL,
        {"serviceKey": key, "pageNo": 1, "numOfRows": 5},
        cache_name="smoke_pharmacy_p1",
        refresh=refresh,
    )
    items, total = parse_egen_xml(text)
    if not items:
        sys.exit("[실패] 약국 API 응답에 item 이 없습니다. 캐시/파라미터 확인 필요.")
    fields = sorted({k for it in items for k in it})
    duty_fields = [f for f in fields if "duty" in f.lower() and "time" in f.lower()]
    print(f"  totalCount = {total}")
    print(f"  item 필드 {len(fields)}개: {', '.join(fields)}")
    print(f"  영업시간 관련 필드: {', '.join(duty_fields) or '(발견 못함 — 확인 필요)'}")
    show_samples(items)
    record += [
        f"- 약국 API 호출 성공. totalCount = **{total}**",
        f"- 약국 item 전체 필드({len(fields)}개): `{'`, `'.join(fields)}`",
        f"- 영업시간 관련 필드(확정): `{'`, `'.join(duty_fields) or '없음 — 수동 확인 필요'}`",
    ]

    # ---------------------------------------------- 2) 응급의료기관 API
    print("\n" + "=" * 60)
    print("[2/2] 응급의료기관 API 1페이지 호출")
    em_items, em_total, em_op = None, None, None
    for op in EMERGENCY_OP_CANDIDATES:
        url = f"{EMERGENCY_BASE}/{op}"
        print(f"  오퍼레이션 시도: {op}")
        try:
            text = api_get(
                url,
                {"serviceKey": key, "pageNo": 1, "numOfRows": 5},
                cache_name=f"smoke_emergency_{op}_p1",
                refresh=refresh,
            )
            em_items, em_total = parse_egen_xml(text)
            if em_items:
                em_op = op
                break
        except (RuntimeError, Exception) as e:  # 다음 후보로
            print(f"    실패: {e}")
    if not em_items:
        record += ["- 응급의료기관 API: 후보 오퍼레이션 모두 실패 — 활용가이드로 오퍼레이션명 확인 필요"]
        record_to_progress(record)
        sys.exit("[실패] 응급의료기관 API 후보 오퍼레이션 모두 실패.")
    em_fields = sorted({k for it in em_items for k in it})
    print(f"  성공 오퍼레이션 = {em_op}, totalCount = {em_total}")
    print(f"  item 필드 {len(em_fields)}개: {', '.join(em_fields)}")
    show_samples(em_items)
    record += [
        f"- 응급의료기관 API 호출 성공. 오퍼레이션(확정) = `{em_op}`, totalCount = **{em_total}**",
        f"- 응급의료기관 item 전체 필드({len(em_fields)}개): `{'`, `'.join(em_fields)}`",
    ]

    record_to_progress(record)
    print("\n[스모크 테스트 전체 성공] 이제 P1(전수 수집)으로 진행 가능합니다.")


if __name__ == "__main__":
    main()
