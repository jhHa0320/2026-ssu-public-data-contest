# -*- coding: utf-8 -*-
"""utils.py 단위 테스트 — API 키 없이 실행 가능한 부분만 검증.

실행: python scripts/98_test_utils.py
검증 항목:
  1) read_csv_kr: cp949 / utf-8-sig 파일 모두 읽기
  2) api_get: 캐시 파일이 있으면 네트워크 호출 없이 캐시 반환
  3) parse_egen_xml: 정상 응답 파싱 + 오류 코드 감지
  4) setup_korean_font: 예외 없이 폰트 설정
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import utils
from utils import api_get, parse_egen_xml, read_csv_kr, setup_korean_font

failures = []


def check(name, cond):
    print(f"  {'PASS' if cond else 'FAIL'}  {name}")
    if not cond:
        failures.append(name)


# 1) read_csv_kr ------------------------------------------------------------
tmp = Path(tempfile.mkdtemp())
csv_cp949 = tmp / "cp949.csv"
csv_cp949.write_text("지역,값\n서울특별시,10\n관악구,20\n", encoding="cp949")
df = read_csv_kr(csv_cp949)
check("read_csv_kr cp949 읽기", list(df["지역"]) == ["서울특별시", "관악구"])

csv_utf8 = tmp / "utf8.csv"
csv_utf8.write_text("지역,값\n동작구,30\n", encoding="utf-8-sig")
df = read_csv_kr(csv_utf8)
check("read_csv_kr utf-8-sig 읽기", df["값"].iloc[0] == 30)

# 2) api_get 캐시 우선 -------------------------------------------------------
# DATA_RAW 를 임시 폴더로 바꿔치기 후, 캐시를 미리 심고 존재하지 않는 URL 호출
utils.DATA_RAW = tmp
(tmp / "cache_test.xml").write_text("<response>cached!</response>", encoding="utf-8")
result = api_get("http://192.0.2.1/none", {}, cache_name="cache_test")  # TEST-NET 주소
check("api_get 캐시 히트 시 네트워크 미호출", result == "<response>cached!</response>")

# 3) parse_egen_xml ----------------------------------------------------------
ok_xml = """<response><header><resultCode>00</resultCode><resultMsg>NORMAL</resultMsg></header>
<body><totalCount>2</totalCount><items>
<item><dutyName>가나약국</dutyName><dutyTime1s>0900</dutyTime1s></item>
<item><dutyName>다라약국</dutyName><dutyTime1s>1000</dutyTime1s></item>
</items></body></response>"""
items, total = parse_egen_xml(ok_xml)
check("parse_egen_xml 건수", total == 2 and len(items) == 2)
check("parse_egen_xml 필드", items[0] == {"dutyName": "가나약국", "dutyTime1s": "0900"})

err_xml = "<response><header><resultCode>22</resultCode><resultMsg>LIMIT EXCEEDED</resultMsg></header></response>"
try:
    parse_egen_xml(err_xml)
    check("parse_egen_xml 오류코드 감지", False)
except RuntimeError as e:
    check("parse_egen_xml 오류코드 감지", "22" in str(e))

# 4) 한글 폰트 ---------------------------------------------------------------
try:
    setup_korean_font()
    import matplotlib
    check("setup_korean_font 실행", True)
    print(f"    (적용 폰트: {matplotlib.rcParams['font.family']})")
except Exception as e:
    check(f"setup_korean_font 실행 — {e}", False)

print()
if failures:
    sys.exit(f"[실패] {len(failures)}개: {failures}")
print("[성공] utils 단위 테스트 전부 통과")
