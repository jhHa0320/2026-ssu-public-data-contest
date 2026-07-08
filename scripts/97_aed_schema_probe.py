# -*- coding: utf-8 -*-
"""G 폴백 대비: AED API 응답 구조 1회 확인·스키마 기록 (PLAN.md P2 병행 항목).

CLAUDE.md §4-3 에 명시된 오퍼레이션(getEgytAedManageInfoInqire)과
FullData 내려받기 후보 오퍼레이션을 순서대로 소량(numOfRows=3) 호출해,
실제 응답에서 확인된 오퍼레이션명·필드명을 docs/progress.md 에 기록한다.

실행: .venv/Scripts/python scripts/97_aed_schema_probe.py [--refresh]
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from utils import DOCS_DIR, api_get, load_api_key, parse_egen_xml

BASE = "http://apis.data.go.kr/B552657/AEDInfoInqireService"
OP_CANDIDATES = ["getEgytAedManageInfoInqire", "getAedFullDown"]
MARK_BEGIN = "<!-- AED_SCHEMA_BEGIN -->"
MARK_END = "<!-- AED_SCHEMA_END -->"


def record(lines):
    progress = DOCS_DIR / "progress.md"
    block = "\n".join([MARK_BEGIN, "## AED API 스키마 (97_aed_schema_probe.py 자동 기록)", *lines, MARK_END])
    text = progress.read_text(encoding="utf-8") if progress.exists() else ""
    if MARK_BEGIN in text:
        text = re.sub(re.escape(MARK_BEGIN) + r".*?" + re.escape(MARK_END), block, text, flags=re.DOTALL)
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    progress.write_text(text, encoding="utf-8")
    print(f"\n[기록 완료] {progress}")


def main():
    refresh = "--refresh" in sys.argv
    key = load_api_key()
    lines = []
    for op in OP_CANDIDATES:
        print(f"오퍼레이션 시도: {op}")
        try:
            text = api_get(
                f"{BASE}/{op}",
                {"serviceKey": key, "pageNo": 1, "numOfRows": 3},
                cache_name=f"aed_probe_{op}",
                refresh=refresh,
            )
            items, total = parse_egen_xml(text)
        except Exception as e:
            print(f"  실패: {e}")
            lines.append(f"- `{op}`: 실패 — {e}")
            continue
        fields = sorted({k for it in items for k in it})
        print(f"  성공: totalCount = {total}, 필드 {len(fields)}개")
        for k, v in (items[0] if items else {}).items():
            print(f"    {k}: {v}")
        lines.append(f"- `{op}`: 성공. totalCount = **{total}**, 필드({len(fields)}개): `{'`, `'.join(fields)}`")
    record(lines)


if __name__ == "__main__":
    main()
