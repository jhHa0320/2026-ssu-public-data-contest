# -*- coding: utf-8 -*-
"""영업시간 전처리: 약국×주 168시간 불리언 그리드 생성 (CLAUDE.md §8-C-1).

입력: data/processed/pharmacy.parquet (01_collect_pharmacy.py 산출)
출력: data/processed/hours_grid.parquet
  - hpid + h000~h167 (월0시=슬롯0 … 일23시=슬롯167) + hol00~hol23 (공휴일 24시간)
  - 요일 매핑: dutyTime1~7 = 월~일, dutyTime8 = 공휴일(별도 24슬롯으로 분리 저장)

시간 규칙:
  - 종료 < 시작 이면 자정 넘김으로 보고 종료에 +24h (익일 처리)
  - 단, 자정 넘김 스팬이 20시간을 초과하면 무효(오기입)로 보고 제외.
    근거: 실측 분포가 이봉 — 정상 심야약국은 최대 16.5h대(예: 0900~0100,
    365약국류)인 반면 20h 초과 23쌍은 전부 마감이 개점 직전(0900~0800 등,
    오전/오후 오기입 패턴). 이를 종야 영업으로 해석하면 심야 공백을
    과소평가한다 (2026-07-08 코드 검토 F1 반영)
  - 시작 == 종료 는 무효값으로 보고 해당 요일 정보 없음 처리
    (전량 44쌍·0.02% — 24시간 영업으로 해석하면 심야 접근성 과대평가 위험,
     근거: outputs/tables/quality_report.csv)
  - "2400" 이상의 시각(2430, 2500 등)은 익일 시각으로 그대로 분 환산.
    시(hh)가 30 이상이면 무효
  - 결측 요일 = 휴무로 간주 (일요일 결측 79.4% — 기획서 한계 절에 가정 명시)
  - 어떤 시간 슬롯에 1분이라도 영업하면 해당 슬롯은 '영업 중'으로 마킹

실행: .venv/Scripts/python scripts/04_preprocess_hours.py           → 그리드 생성
      .venv/Scripts/python scripts/04_preprocess_hours.py --test    → 단위 테스트만
"""
import re
import sys

# Windows 콘솔(cp949)에서 한글·특수문자 print 오류 방지
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

WEEK_MINUTES = 7 * 24 * 60  # 10080
WEEK_SLOTS = 7 * 24  # 168
MAX_OVERNIGHT_MIN = 20 * 60  # 자정 넘김 유효 상한(초과 시 오기입으로 무효)


def parse_hhmm(value):
    """'0900'/'900'/'09:00'/'2430' 등을 자정 기준 경과 분(int)으로 변환.

    결측(None, '', 공백, 숫자 아님)은 None.
    24시 이상(2400, 2500 등)은 익일 시각으로 1440분을 넘는 값 그대로 반환.
    """
    if value is None:
        return None
    s = re.sub(r"[^\d]", "", str(value))
    if not s or len(s) > 4:
        return None
    s = s.zfill(4)
    hh, mm = int(s[:2]), int(s[2:])
    if mm >= 60 or hh >= 30:
        return None
    return hh * 60 + mm


def day_open_slots(day_idx, open_val, close_val):
    """하루치 (요일, 시작, 종료) → 영업 중인 주간 시간 슬롯(0~167) 집합.

    day_idx: 0=월 ~ 6=일. 시작/종료는 parse_hhmm 이 받는 원시 문자열.
    결측이 하나라도 있으면 빈 집합(그날 영업 정보 없음으로 처리).
    """
    o, c = parse_hhmm(open_val), parse_hhmm(close_val)
    if o is None or c is None or o == c:  # 결측·시작==종료(무효) → 정보 없음
        return set()
    if c < o:
        c += 24 * 60  # 자정 넘김
        if c - o > MAX_OVERNIGHT_MIN:  # 스팬 20h 초과 = 오기입 → 무효
            return set()
    base = day_idx * 24 * 60
    slots = set()
    start, end = base + o, base + c
    first_slot = start // 60
    last_slot = (end - 1) // 60  # end 는 개구간이므로 -1
    for slot in range(first_slot, last_slot + 1):
        slots.add(slot % WEEK_SLOTS)  # 일요일 심야 → 월요일로 순환
    return slots


def weekly_vector(day_hours):
    """{요일idx: (시작, 종료)} → 길이 168 불리언 리스트.

    day_hours 예: {0: ('0900', '1830'), 6: (None, None)}
    항목이 없는 요일·결측 요일은 그날 휴무로 간주.
    """
    open_slots = set()
    for day_idx, pair in day_hours.items():
        if pair is None:
            continue
        open_slots |= day_open_slots(day_idx, pair[0], pair[1])
    return [slot in open_slots for slot in range(WEEK_SLOTS)]


# ------------------------------------------------------------------ 테스트
def _run_tests():
    failures = []

    def check(name, cond):
        print(f"  {'PASS' if cond else 'FAIL'}  {name}")
        if not cond:
            failures.append(name)

    # parse_hhmm
    check("parse_hhmm 정상 '0900'→540", parse_hhmm("0900") == 540)
    check("parse_hhmm 3자리 '900'→540", parse_hhmm("900") == 540)
    check("parse_hhmm 콜론 '18:30'→1110", parse_hhmm("18:30") == 1110)
    check("parse_hhmm 24시 표기 '2400'→1440", parse_hhmm("2400") == 1440)
    check("parse_hhmm 익일 '2530'→1530", parse_hhmm("2530") == 1530)
    check("parse_hhmm 결측 None", parse_hhmm(None) is None)
    check("parse_hhmm 결측 ''", parse_hhmm("") is None)
    check("parse_hhmm 비정상 분 '0999'", parse_hhmm("0999") is None)
    check("parse_hhmm 비정상 시 '9800'", parse_hhmm("9800") is None)

    # 일반 영업: 월 09:00~18:30 → 월 9시~18시 슬롯(9~18)
    s = day_open_slots(0, "0900", "1830")
    check("일반 영업 월 0900~1830 → 슬롯 9~18", s == set(range(9, 19)))

    # 자정 넘김: 화(1) 22:00~02:00 → 화 22,23 + 수 0,1
    s = day_open_slots(1, "2200", "0200")
    expect = {24 + 22, 24 + 23, 48 + 0, 48 + 1}
    check("자정 넘김 화 2200~0200", s == expect)

    # 24시간: 0000~2400 → 그날 24슬롯 전부
    s = day_open_slots(2, "0000", "2400")
    check("24시간 수 0000~2400 → 24슬롯", s == set(range(48, 72)))

    # 시작==종료 → 무효값(해당 요일 정보 없음)
    s = day_open_slots(3, "0900", "0900")
    check("시작==종료 목 0900~0900 → 무효(빈 집합)", s == set())

    # 자정 넘김 스팬 검사: 16h(정상 심야약국) 유효 / 20h 초과(오기입) 무효
    s = day_open_slots(0, "0900", "0100")  # 월 9시~화 1시 → 슬롯 9~24
    check("심야약국 월 0900~0100 → 16슬롯", s == set(range(9, 25)))
    check("오기입 월 0900~0800(23h) → 무효", day_open_slots(0, "0900", "0800") == set())

    # 일요일 심야 → 월요일로 순환
    s = day_open_slots(6, "2300", "0100")
    check("주간 순환 일 2300~0100 → {167, 0}", s == {167, 0})

    # 결측
    check("결측 시작", day_open_slots(0, None, "1800") == set())
    check("결측 종료", day_open_slots(0, "0900", "") == set())

    # weekly_vector
    v = weekly_vector({0: ("0900", "1800"), 6: None})
    check("weekly_vector 길이 168", len(v) == 168)
    check("weekly_vector 월 9시 True", v[9] is True)
    check("weekly_vector 월 8시 False", v[8] is False)
    check("weekly_vector 합계 9", sum(v) == 9)

    print()
    if failures:
        sys.exit(f"[실패] {len(failures)}개 테스트 실패: {failures}")
    print("[성공] 영업시간 파서 단위 테스트 전부 통과")


# ------------------------------------------------------------ 그리드 생성
def main():
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import numpy as np
    import pandas as pd

    from utils import DATA_PROCESSED

    src = DATA_PROCESSED / "pharmacy.parquet"
    if not src.exists():
        sys.exit(f"[중단] {src} 가 없습니다. 01_collect_pharmacy.py 를 먼저 실행하세요.")
    df = pd.read_parquet(src)
    n = len(df)
    print(f"약국 {n}건 → 168시간 그리드 생성 시작")

    week = np.zeros((n, WEEK_SLOTS), dtype=bool)
    holiday = np.zeros((n, 24), dtype=bool)
    for idx, row in enumerate(df.itertuples(index=False)):
        for d in range(1, 8):  # 1=월 … 7=일 → day_idx 0~6
            slots = day_open_slots(d - 1, getattr(row, f"dutyTime{d}s", None),
                                   getattr(row, f"dutyTime{d}c", None))
            for s in slots:
                week[idx, s] = True
        hol = day_open_slots(0, getattr(row, "dutyTime8s", None),
                             getattr(row, "dutyTime8c", None))
        for s in hol:  # day_idx 0 기준 슬롯(0~23 + 자정넘김 시 24~) → 24시간으로 접기
            holiday[idx, s % 24] = True

    cols = {"hpid": df["hpid"].values}
    cols.update({f"h{h:03d}": week[:, h] for h in range(WEEK_SLOTS)})
    cols.update({f"hol{h:02d}": holiday[:, h] for h in range(24)})
    out = pd.DataFrame(cols)
    dst = DATA_PROCESSED / "hours_grid.parquet"
    out.to_parquet(dst, index=False)
    print(f"[저장] {dst} ({len(out)}건 × {len(out.columns)}컬럼)")

    # ------------------------------------------------------------ 검산·요약
    print("\n=== 검산·요약 ===")
    any_open = week.any(axis=1)
    print(f"주중 1시간 이상 영업 정보 보유: {any_open.sum()}건 / 전무: {(~any_open).sum()}건")
    mean_hours = week.sum(axis=1)[any_open].mean()
    print(f"영업 정보 보유 약국의 주당 평균 영업시간: {mean_hours:.1f}시간 (상식 범위 40~70h 기대)")
    probes = {"월 10시": 10, "월 03시": 3, "토 15시": 5 * 24 + 15, "일 14시": 6 * 24 + 14, "일 03시": 6 * 24 + 3}
    for label, slot in probes.items():
        c = int(week[:, slot].sum())
        print(f"  {label} 영업 중: {c}건 ({c / n:.1%})")
    print(f"  공휴일 14시 영업 중: {int(holiday[:, 14].sum())}건")
    if not (30 <= mean_hours <= 80):
        sys.exit("[중단] 주당 평균 영업시간이 상식 범위(30~80h) 밖 — 파싱 로직 점검 필요")
    if not (week[:, 10].sum() > week[:, 3].sum() * 10):
        sys.exit("[중단] 월 10시 영업 수가 월 3시의 10배 미만 — 파싱 로직 점검 필요")
    print("[성공] 그리드 생성·검산 완료")


if __name__ == "__main__":
    if "--test" in sys.argv:
        _run_tests()
    else:
        print("04_preprocess_hours.py — 단위 테스트 선실행 후 그리드 생성\n")
        _run_tests()
        print()
        main()
