# -*- coding: utf-8 -*-
"""
매도 신호 판단기 (초보자용)
==========================

룰: "주가가 한참 오른 뒤 역대급 거래량이 터졌는데도
     주가가 더 못 가고 제자리에서 멈추면 매도한다"

사용법:
  1) 매도신호_판단.bat 더블클릭 → 종목명을 입력
  2) python sell_check.py 삼성전자 SK하이닉스      ← 여러 개도 가능

처음 한 번만 설치:
  pip install finance-datareader pandas matplotlib
"""

import sys
import os
from datetime import datetime

# ─────────────────────────────────────────────
# 판단 기준 (숫자만 바꾸면 기준이 바뀝니다)
# ─────────────────────────────────────────────
바닥_기간 = 120          # 최근 몇 거래일(약 6개월) 중 최저가를 '바닥'으로 볼지
바닥대비_상승기준 = 0.50  # 바닥 대비 +50% 이상이면 '한참 오름'
이평선_이격기준 = 0.20    # 또는 20일 평균가보다 +20% 이상 높으면 '한참 오름'
평균거래량_기간 = 50      # 평소 거래량 = 최근 50일 평균
거래량_배수기준 = 3.0     # 평소의 3배 이상 + 상승 시작 후 최대면 '역대급 거래량'
제자리_등락기준 = 0.01    # 그날 상승률이 +1% 이하면 '제자리'
제자리_위치기준 = 0.5     # 또는 종가가 그날 가격범위의 아래쪽 절반이면 '제자리'
확인_기간 = 2            # 신호 후 며칠 동안 그날 저가를 깨는지 지켜볼지
#   (2026-11 백테스트: 강한 신호 뒤 1~2일 안에 깨진 경우만 효과가 있었고, 3일째 이후 깨진 건 차이가 없었음)
신호_찾는_기간 = 10       # 최근 며칠 안에 신호가 있었는지 찾을지
강한신호_상승기준 = 1.00   # 바닥 대비 +100% 이상 오른 뒤의 신호는 '강한 신호'
# (또는 '그날 +1% 이하' 와 '종가 아래쪽 절반' 을 둘 다 만족해도 '강한 신호')
# ※ 매도 판정은 '강한 신호'일 때만 냅니다. 보통 강도 신호는 저가를 깨도 과거에 오히려 더 오른 경우가
#   많아서(60일 뒤 평균 +17%) '참고'로만 보여줍니다.
분할의심_배수 = 3.0       # 거래정지(2일 이상) 뒤 거래량이 이전의 3배 이상으로 '계단식' 뛰면 액면분할 등으로 보고
#   그 전후 50일은 거래량 비교(조건 ②)를 하지 않음 (가격은 분할 보정되지만 거래량은 보정이 안 되기 때문)

# ── 매수 룰 기준 ──
# "주가가 한참 떨어진 바닥에서 거래량이 터지는데도 주가가 더 안 빠지면 매수"
고점_기간 = 120             # 최근 몇 거래일(약 6개월) 중 최고가를 '고점'으로 볼지
고점대비_하락기준 = -0.35    # 고점 대비 -35% 이하면 '한참 떨어짐'
이평선_하락이격기준 = -0.15  # 또는 20일 평균가보다 -15% 이하로 낮으면 '한참 떨어짐'
매수_거래량_배수기준 = 3.0   # 평소의 3배 이상 + 하락 시작 후 최대면 '거래량 폭발'
안빠짐_등락기준 = -0.01      # 그날 등락률이 -1% 이상이면 '더 안 빠짐'
안빠짐_위치기준 = 0.5        # 또는 종가가 그날 가격범위의 위쪽 절반이면 '더 안 빠짐'(아래꼬리)
시장필터_기간 = 200          # 매수 신호 날 시장 지수가 200일 평균선 위(=시장은 멀쩡)면 '주의'로 낮춤
시장급락_기간 = 120          # 시장 지수의 최근 몇 거래일(약 6개월) 최고점과 비교할지
시장급락_기준 = -0.10        # 지수가 200일선 아래이면서 그 고점 대비 -10% 이하면 '시장 급락' → 진짜 매수 신호
#   (2026-11 백테스트: 200일선 아래여도 지수가 -10%까지 안 빠진 '어정쩡한 약세'에서는 60일 뒤 오른 확률 41~44%로
#    그냥 많이 떨어진 종목만도 못했음 → '주의'로 낮춤)
추가매수_기간 = 9            # 신호 후 며칠 안에 종가가 신호일 저가 아래로 내려오면 '2차 매수 기회'로 볼지
#   (신호가 화면에 보이는 기간 = 신호일 포함 10거래일과 맞춤)
#   (2026-11 백테스트: 시장 급락 때 신호의 약 절반이 이렇게 내려왔고, 내려온 날 산 경우 60일 뒤 오른 확률 81% —
#    같은 신호를 신호일에 산 것(69%)보다 좋았음. 2주가 지난 뒤 처음 깨진 경우는 51%로 동전 던지기 → 신호 효력 끝)


def 줄(문자="─", 길이=56):
    print(문자 * 길이)


def 원(x):
    return f"{x:,.0f}원"


def 퍼센트(x, 부호=True):
    return f"{x * 100:+.1f}%" if 부호 else f"{x * 100:.1f}%"


# ─────────────────────────────────────────────
# 데이터
# ─────────────────────────────────────────────
def 라이브러리_확인():
    try:
        import pandas  # noqa
        import FinanceDataReader  # noqa
    except ImportError:
        print("필요한 프로그램이 설치되어 있지 않습니다.")
        print("명령 프롬프트(cmd)에서 아래 한 줄을 실행한 뒤 다시 실행하세요:\n")
        print("    pip install finance-datareader pandas matplotlib\n")
        input("엔터를 누르면 종료합니다.")
        sys.exit(1)


_종목목록 = None


def 종목목록():
    global _종목목록
    if _종목목록 is None:
        import FinanceDataReader as fdr
        lst = fdr.StockListing("KRX")
        code_col = "Code" if "Code" in lst.columns else "Symbol"
        _종목목록 = list(zip(lst[code_col].astype(str).str.zfill(6), lst["Name"].astype(str)))
    return _종목목록


def 종목찾기(입력):
    """종목명 또는 6자리 코드 → (코드, 이름). 못 찾으면 None"""
    입력 = 입력.strip()
    목록 = 종목목록()
    if 입력.isdigit() and len(입력) == 6:
        for c, n in 목록:
            if c == 입력:
                return c, n
        return 입력, 입력
    정리 = lambda s: s.replace(" ", "").upper()
    for c, n in 목록:
        if 정리(n) == 정리(입력):
            return c, n
    후보 = [(c, n) for c, n in 목록 if 정리(입력) in 정리(n)]
    if len(후보) == 1:
        return 후보[0]
    if not 후보:
        print(f"\n'{입력}' 종목을 찾을 수 없습니다. 이름을 다시 확인하세요.")
    else:
        print(f"\n'{입력}'(으)로 찾은 종목이 여러 개입니다. 정확한 이름으로 다시 입력하세요:")
        for c, n in 후보[:15]:
            print(f"   - {n} ({c})")
    return None


def 주가_불러오기(코드):
    import FinanceDataReader as fdr
    import pandas as pd
    시작 = (pd.Timestamp.today() - pd.Timedelta(days=500)).strftime("%Y-%m-%d")
    df = fdr.DataReader(코드, 시작)
    df = df[["Open", "High", "Low", "Close", "Volume"]]
    분할의심 = 분할의심일(df)
    df = df[(df["Volume"] > 0) & (df["Close"] > 0)].copy()
    df.index = pd.to_datetime(df.index)
    df["분할의심"] = df.index.isin(pd.to_datetime(분할의심))
    return df


def 분할의심일(원본):
    """거래정지(거래량 0인 날 2일 이상 연속) 뒤 거래량이 계단식으로 뛴 '거래 재개일' 목록.
    액면분할·무상증자는 가격만 보정되고 거래량은 보정이 안 되어, '역대급 거래량'으로 잘못 잡히기 쉬움."""
    v = 원본["Volume"].values
    n, 결과, i = len(v), [], 0
    while i < n:
        if v[i] == 0:
            j = i
            while j < n and v[j] == 0:
                j += 1
            if j - i >= 2 and j < n:
                전 = [x for x in v[max(0, i - 20):i] if x > 0]
                후 = [x for x in v[j:j + 20] if x > 0]
                if 전 and 후:
                    import statistics
                    if statistics.median(후) >= 분할의심_배수 * statistics.median(전):
                        결과.append(원본.index[j])
            i = j
        else:
            i += 1
    return 결과


def 거래량_왜곡(df, 시작, 끝):
    """시작~끝(위치) 사이에 분할 의심일이 있으면 True"""
    if "분할의심" not in df.columns:
        return False
    return bool(df["분할의심"].iloc[max(0, 시작):끝 + 1].any())


_시장 = None


def 시장_구분(코드):
    """종목코드 → 'KOSPI' / 'KOSDAQ' (모르면 KOSPI)"""
    global _시장
    if _시장 is None:
        import FinanceDataReader as fdr
        lst = fdr.StockListing("KRX")
        code_col = "Code" if "Code" in lst.columns else "Symbol"
        _시장 = dict(zip(lst[code_col].astype(str).str.zfill(6), lst["Market"].astype(str)))
    return "KOSDAQ" if "KOSDAQ" in _시장.get(str(코드), "") else "KOSPI"


def 지수_불러오기(시장):
    return 주가_불러오기("KQ11" if 시장 == "KOSDAQ" else "KS11")


def 시장_상황(지수df, 날짜):
    """그날 지수가 200일 평균선 위인지(시장 강세) 계산. 데이터가 모자라면 None"""
    c = 지수df["Close"]
    c = c[c.index <= 날짜]
    if len(c) < 시장필터_기간:
        return None
    평균 = c.iloc[-시장필터_기간:].mean()
    고점 = c.iloc[-시장급락_기간:].max()
    고점대비 = c.iloc[-1] / 고점 - 1
    강세 = bool(c.iloc[-1] > 평균)
    급락 = bool(not 강세 and 고점대비 <= 시장급락_기준)
    return dict(지수=c.iloc[-1], 평균선=평균, 강세=강세, 고점대비=고점대비, 급락=급락,
                구분="강세" if 강세 else ("급락" if 급락 else "약세"))


# ─────────────────────────────────────────────
# 판단
# ─────────────────────────────────────────────
def 하루_검사(df, i):
    """i번째 날이 세 가지 조건을 만족하는지 계산"""
    c, h, l, v = df["Close"], df["High"], df["Low"], df["Volume"]
    if i < 바닥_기간 + 1:
        return None
    구간 = c.iloc[i - 바닥_기간 + 1:i + 1]
    바닥가 = 구간.min()
    바닥일 = 구간.idxmin()
    바닥위치 = df.index.get_loc(바닥일)

    상승률 = c.iloc[i] / 바닥가 - 1
    이평20 = c.iloc[i - 19:i + 1].mean()
    이격률 = c.iloc[i] / 이평20 - 1
    조건1 = 상승률 >= 바닥대비_상승기준 or 이격률 >= 이평선_이격기준

    평소거래량 = v.iloc[i - 평균거래량_기간:i].mean()
    거래량배수 = v.iloc[i] / 평소거래량 if 평소거래량 > 0 else 0
    상승후최대 = v.iloc[i] >= v.iloc[바닥위치:i + 1].max()
    왜곡 = 거래량_왜곡(df, min(바닥위치, i - 평균거래량_기간), i)
    조건2 = 거래량배수 >= 거래량_배수기준 and 상승후최대 and not 왜곡

    등락률 = c.iloc[i] / c.iloc[i - 1] - 1
    폭 = h.iloc[i] - l.iloc[i]
    종가위치 = (c.iloc[i] - l.iloc[i]) / 폭 if 폭 > 0 else 1.0
    조건3 = 등락률 <= 제자리_등락기준 or 종가위치 <= 제자리_위치기준

    return dict(날짜=df.index[i], 종가=c.iloc[i], 고가=h.iloc[i], 저가=l.iloc[i],
                바닥가=바닥가, 바닥일=바닥일, 상승률=상승률, 이격률=이격률, 조건1=조건1,
                거래량=v.iloc[i], 평소거래량=평소거래량, 거래량배수=거래량배수,
                상승후최대=상승후최대, 조건2=bool(조건2), 거래량왜곡=왜곡,
                등락률=등락률, 종가위치=종가위치, 조건3=bool(조건3),
                강한신호=bool(상승률 >= 강한신호_상승기준
                          or (등락률 <= 제자리_등락기준 and 종가위치 <= 제자리_위치기준)),
                신호=bool(조건1 and 조건2 and 조건3))


def 하루_검사_매수(df, i):
    """매수 룰: i번째 날이 세 가지 조건을 만족하는지 계산"""
    c, h, l, v = df["Close"], df["High"], df["Low"], df["Volume"]
    if i < 고점_기간 + 1:
        return None
    구간 = c.iloc[i - 고점_기간 + 1:i + 1]
    고점가 = 구간.max()
    고점일 = 구간.idxmax()
    고점위치 = df.index.get_loc(고점일)

    하락률 = c.iloc[i] / 고점가 - 1
    이평20 = c.iloc[i - 19:i + 1].mean()
    이격률 = c.iloc[i] / 이평20 - 1
    조건1 = 하락률 <= 고점대비_하락기준 or 이격률 <= 이평선_하락이격기준

    평소거래량 = v.iloc[i - 평균거래량_기간:i].mean()
    거래량배수 = v.iloc[i] / 평소거래량 if 평소거래량 > 0 else 0
    하락후최대 = v.iloc[i] >= v.iloc[고점위치:i + 1].max()
    왜곡 = 거래량_왜곡(df, min(고점위치, i - 평균거래량_기간), i)
    조건2 = 거래량배수 >= 매수_거래량_배수기준 and 하락후최대 and not 왜곡

    등락률 = c.iloc[i] / c.iloc[i - 1] - 1
    폭 = h.iloc[i] - l.iloc[i]
    종가위치 = (c.iloc[i] - l.iloc[i]) / 폭 if 폭 > 0 else 0.0
    조건3 = 등락률 >= 안빠짐_등락기준 or 종가위치 >= 안빠짐_위치기준

    return dict(날짜=df.index[i], 종가=c.iloc[i], 고가=h.iloc[i], 저가=l.iloc[i],
                고점가=고점가, 고점일=고점일, 하락률=하락률, 이격률=이격률, 조건1=bool(조건1),
                거래량=v.iloc[i], 평소거래량=평소거래량, 거래량배수=거래량배수,
                하락후최대=bool(하락후최대), 조건2=bool(조건2), 거래량왜곡=왜곡,
                등락률=등락률, 종가위치=종가위치, 조건3=bool(조건3),
                신호=bool(조건1 and 조건2 and 조건3))


def 판단(df, 검사=None):
    """검사 함수(기본: 매도 룰)로 오늘 상태와 최근 신호일을 찾음"""
    검사 = 검사 or 하루_검사
    n = len(df)
    # 최근 '신호_찾는_기간' 안에서 가장 최근 신호일 찾기
    신호날 = None
    for i in range(n - 1, max(n - 1 - 신호_찾는_기간, 0), -1):
        r = 검사(df, i)
        if r and r["신호"]:
            신호날 = (i, r)
            break
    오늘 = 검사(df, n - 1)
    return 오늘, 신호날


def 판단_매수(df):
    return 판단(df, 하루_검사_매수)


def 매도_단계(df, 신호날):
    """매도 신호 이후 흐름을 한 단계로 정리 (앱·명령창·알림 메일이 모두 이 함수를 씀)
    단계: '확인완료'(강한 신호 + 확인기간 안에 저가 이탈 → 매도) / '무효'(이후 고가 돌파) /
          '확인중'(강한 신호, 아직 확인기간) / '지킴'(강한 신호, 확인기간 동안 저가 지킴) /
          '보통'(보통 강도 신호 → 매도 판정 안 함)"""
    i, r = 신호날
    이후 = df.iloc[i + 1:]
    확인구간 = 이후.head(확인_기간)
    이탈 = 확인구간[확인구간["Close"] < r["저가"]]
    이탈일 = 이탈.index[0] if len(이탈) else None
    돌파 = bool((이후["Close"] > r["고가"]).any()) if len(이후) else False
    지난날 = len(df) - 1 - i
    강함 = bool(r.get("강한신호", False))
    if 강함 and 이탈일 is not None:
        단계 = "확인완료"
    elif 돌파:
        단계 = "무효"
    elif not 강함:
        단계 = "보통"
    elif 지난날 < 확인_기간:
        단계 = "확인중"
    else:
        단계 = "지킴"
    return dict(단계=단계, 이후=이후, 이탈일=이탈일, 돌파=돌파, 지난날=지난날, 강함=강함,
                다음날이탈=bool(이탈일 is not None and len(이후) and 이후.index[0] == 이탈일))


def 매수_단계(df, 신호날, 시장=None):
    """매수 신호 이후 흐름을 한 단계로 정리 (앱·알림 메일이 모두 이 함수를 씀)
    시장: 시장_상황() 결과(신호일 기준). None이면 시장 필터 생략
    단계: '시장강세'(시장은 멀쩡한데 이 종목만 폭락 → 주의) / '시장약세'(시장이 어정쩡하게 약함 → 주의) /
          '2차매수'(추가매수_기간 안에 처음 저가 아래로 내려온 날이 오늘) /
          '2차지남'(그 전에 이미 저가 아래로 내려왔었음) / '1차'(아직 저가를 지키는 중)"""
    i, r = 신호날
    이후 = df.iloc[i + 1:]
    구간 = 이후.head(추가매수_기간)
    이탈 = 구간[구간["Close"] < r["저가"]]
    이탈일 = 이탈.index[0] if len(이탈) else None
    지난날 = len(df) - 1 - i
    if 시장 and 시장.get("강세"):
        단계 = "시장강세"
    elif 시장 and not 시장.get("급락", True):
        단계 = "시장약세"
    elif 이탈일 is not None and 이탈일 == df.index[-1]:
        단계 = "2차매수"
    elif 이탈일 is not None:
        단계 = "2차지남"
    else:
        단계 = "1차"
    return dict(단계=단계, 이후=이후, 이탈일=이탈일, 지난날=지난날,
                남은날=max(0, 추가매수_기간 - 지난날),
                이탈가=(float(이탈["Close"].iloc[0]) if 이탈일 is not None else None))


def 체크(조건):
    return "[O] 충족" if 조건 else "[X] 아님"


def 세_조건_출력(r, 제목):
    print(f"\n{제목}  ({r['날짜']:%Y-%m-%d}, 종가 {원(r['종가'])})")
    줄()
    print(f" 1. 한참 올랐나?        {체크(r['조건1'])}")
    print(f"    - 6개월 최저가 {원(r['바닥가'])}({r['바닥일']:%m/%d}) 대비 {퍼센트(r['상승률'])}"
          f"   (기준 {퍼센트(바닥대비_상승기준)} 이상)")
    print(f"    - 20일 평균가 대비 {퍼센트(r['이격률'])}   (기준 {퍼센트(이평선_이격기준)} 이상)")
    print(f"      → 둘 중 하나만 넘으면 충족")
    print(f" 2. 역대급 거래량인가?  {체크(r['조건2'])}")
    print(f"    - 평소의 {r['거래량배수']:.1f}배   (기준 {거래량_배수기준:.0f}배 이상)")
    print(f"    - 상승 시작 후 최대 거래량인가? {'예' if r['상승후최대'] else '아니오'}")
    print(f"      → 둘 다 맞아야 충족")
    if r.get("거래량왜곡"):
        print("    ※ 최근 액면분할 등으로 거래량 비교가 왜곡될 수 있어 이 조건은 판단하지 않았습니다.")
    위치말 = "고가 근처" if r["종가위치"] > 0.7 else ("저가 근처" if r["종가위치"] < 0.3 else "중간")
    print(f" 3. 제자리에서 멈췄나?  {체크(r['조건3'])}")
    print(f"    - 그날 등락률 {퍼센트(r['등락률'])}   (기준 {퍼센트(제자리_등락기준)} 이하)")
    print(f"    - 종가가 그날 가격범위의 {위치말}에서 끝남 "
          f"(아래 0% ~ 위 100% 중 {r['종가위치'] * 100:.0f}%)")
    print(f"      → 둘 중 하나만 맞으면 충족")


def 결과_출력(이름, 코드, df, 오늘, 신호날):
    print("\n")
    줄("═")
    print(f" {이름} ({코드})   마지막 거래일: {df.index[-1]:%Y-%m-%d}")
    줄("═")

    if 오늘 is None:
        print(" 상장된 지 얼마 안 되어 데이터가 부족합니다(약 6개월 이상 필요).")
        return

    if 신호날 is None:
        세_조건_출력(오늘, "■ 오늘 상태")
        충족수 = sum(bool(오늘[k]) for k in ("조건1", "조건2", "조건3"))
        print()
        줄("═")
        print(" 판정:  [ 안전 ]  매도 신호 없음")
        줄("═")
        print(f" 세 조건 중 {충족수}개 충족 (세 개 모두 충족해야 신호).")
        print(f" 최근 {신호_찾는_기간}거래일 안에도 신호가 나온 날이 없습니다.")
        if 오늘["조건1"] and not 오늘["조건2"]:
            print(" 다만 주가가 이미 많이 오른 상태이니, 거래량이 갑자기 터지는지 지켜보세요.")
        return

    i, r = 신호날
    세_조건_출력(r, "■ 신호가 나온 날")
    상태 = 매도_단계(df, 신호날)
    지난날, 이후 = 상태["지난날"], 상태["이후"]

    print(f"\n■ 신호 이후 흐름  (신호일로부터 {지난날}거래일 지남)")
    줄()
    print(f"  신호 강도: {'강한 신호' if 상태['강함'] else '보통 강도'}")
    print(f"  신호일 저가 {원(r['저가'])} / 고가 {원(r['고가'])}   현재가 {원(df['Close'].iloc[-1])}")
    if len(이후) == 0:
        print("   (신호가 나온 날이 마지막 거래일이라 아직 이후 흐름이 없습니다)")
    for d, row in 이후.head(확인_기간 + 2).iterrows():
        표시 = "  ← 저가 깨짐" if row["Close"] < r["저가"] else ("  ← 고가 돌파" if row["Close"] > r["고가"] else "")
        print(f"   {d:%m/%d}  종가 {원(row['Close'])}{표시}")

    print()
    줄("═")
    단계 = 상태["단계"]
    if 단계 == "확인완료":
        print(" 판정:  [ 매도 ]  강한 신호 + 확인 완료")
        줄("═")
        print(f" {r['날짜']:%m/%d}에 강한 신호가 나왔고, {상태['이탈일']:%m/%d}에 그날 저가를 깼습니다.")
        print(" 큰 거래량에서 매도 물량이 이겼다는 뜻입니다. 룰대로라면 절반 이상 매도할 때입니다.")
    elif 단계 == "무효":
        print(" 판정:  [ 신호 무효 ]  오히려 고가를 넘어섰음")
        줄("═")
        print(f" {r['날짜']:%m/%d}에 신호가 나왔지만, 이후 그날 고가를 넘어섰습니다.")
        print(" 큰 거래량을 소화하고 다시 올라가는 모습입니다. 신호는 일단 무시해도 됩니다.")
    elif 단계 == "보통":
        print(" 판정:  [ 관망 ]  보통 강도 신호 — 매도 근거 약함")
        줄("═")
        print(f" {r['날짜']:%m/%d}에 세 조건이 맞았지만 보통 강도 신호입니다.")
        print(" 백테스트에서 이런 신호는 저가를 깨도 60일 뒤 오히려 더 오른 경우가 많아 매도 판정을 내지 않습니다.")
        print(" 이미 많이 오른 상태이니, 더 큰 거래량이 터지는 날을 지켜보세요.")
    elif 단계 == "확인중":
        print(" 판정:  [ 주의 ]  강한 신호 발생, 확인 중")
        줄("═")
        print(f" {r['날짜']:%m/%d}에 강한 신호가 나왔습니다. 신호만으로는 과거에 효과가 없었고,")
        print(f" {확인_기간}일 안에 그날 저가({원(r['저가'])})를 깼을 때만 의미가 있었습니다.")
        print(f" → 앞으로 {확인_기간 - 지난날}거래일 동안 종가가 {원(r['저가'])} 아래로 내려가면 매도.")
    else:
        print(" 판정:  [ 관망 ]  강한 신호였지만 저가를 지켰음")
        줄("═")
        print(f" {r['날짜']:%m/%d}에 신호가 나왔지만 {확인_기간}일 동안 저가를 지켰습니다.")
        print(" 백테스트에서는 이런 경우 오히려 더 오른 경우가 많았고, 나중에 저가를 깨는 것도 의미가 없었습니다.")


def 차트_저장(이름, df, 신호날, 폴더):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib import font_manager
        있는글꼴 = {f.name for f in font_manager.fontManager.ttflist}
        for f in ["Malgun Gothic", "AppleGothic", "NanumGothic"]:
            if f in 있는글꼴:
                matplotlib.rcParams["font.family"] = f
                break
        matplotlib.rcParams["axes.unicode_minus"] = False

        d = df.iloc[-120:]
        fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(11, 6), sharex=True,
                                       gridspec_kw={"height_ratios": [3, 1]})
        ax1.plot(d.index, d["Close"], color="#333", lw=1.4, label="종가")
        ax1.plot(d.index, d["Close"].rolling(20).mean(), color="#999", lw=1, ls="--", label="20일 평균")
        ax2.bar(d.index, d["Volume"], color="#bbb", width=0.8)
        if 신호날:
            _, r = 신호날
            ax1.axhline(r["저가"], color="#d33", lw=0.8, ls=":", label="신호일 저가")
            ax1.scatter([r["날짜"]], [r["종가"]], color="#d33", s=70, zorder=5, label="신호")
            ax2.bar([r["날짜"]], [r["거래량"]], color="#d33", width=0.8)
        ax1.set_title(f"{이름}  최근 6개월")
        ax1.legend(loc="upper left", fontsize=9)
        ax2.set_ylabel("거래량")
        fig.tight_layout()
        os.makedirs(폴더, exist_ok=True)
        경로 = os.path.join(폴더, f"{이름}_{df.index[-1]:%Y%m%d}.png")
        fig.savefig(경로, dpi=110)
        plt.close(fig)
        print(f"\n 차트 저장: {경로}")
    except Exception as ex:
        print(f"\n (차트 저장 생략: {ex})")


def 한종목(입력, 차트폴더):
    찾음 = 종목찾기(입력)
    if not 찾음:
        return
    코드, 이름 = 찾음
    try:
        df = 주가_불러오기(코드)
    except Exception as ex:
        print(f"\n{이름}: 주가를 불러오지 못했습니다 ({ex}). 인터넷 연결을 확인하세요.")
        return
    오늘, 신호날 = 판단(df)
    결과_출력(이름, 코드, df, 오늘, 신호날)
    if 오늘 is not None:
        차트_저장(이름, df, 신호날, 차트폴더)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    라이브러리_확인()
    차트폴더 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "차트")

    now = datetime.now()
    if now.weekday() < 5 and 9 <= now.hour < 16:
        print("※ 지금은 장중입니다. 오늘 거래량·종가는 아직 확정되지 않아 판정이 바뀔 수 있습니다.")
        print("   정확한 판단은 장 마감(15:30) 이후에 하세요.")

    if len(sys.argv) > 1:
        for 입력 in sys.argv[1:]:
            한종목(입력, 차트폴더)
        return

    while True:
        입력 = input("\n종목명을 입력하세요 (여러 개는 쉼표로, 끝내려면 엔터): ").strip()
        if not 입력:
            break
        for 하나 in 입력.split(","):
            if 하나.strip():
                한종목(하나, 차트폴더)

    print("\n이 결과는 정해진 룰에 따른 기계적 판정일 뿐, 투자 권유가 아닙니다.")


if __name__ == "__main__":
    main()


# ─────────────────────────────────────────────
# 영문 자판으로 친 한글 → 한글 (예: tkatjdwjswk → 삼성전자)
# ─────────────────────────────────────────────
_자판 = {"q": "ㅂ", "w": "ㅈ", "e": "ㄷ", "r": "ㄱ", "t": "ㅅ", "y": "ㅛ", "u": "ㅕ", "i": "ㅑ",
        "o": "ㅐ", "p": "ㅔ", "a": "ㅁ", "s": "ㄴ", "d": "ㅇ", "f": "ㄹ", "g": "ㅎ", "h": "ㅗ",
        "j": "ㅓ", "k": "ㅏ", "l": "ㅣ", "z": "ㅋ", "x": "ㅌ", "c": "ㅊ", "v": "ㅍ", "b": "ㅠ",
        "n": "ㅜ", "m": "ㅡ", "Q": "ㅃ", "W": "ㅉ", "E": "ㄸ", "R": "ㄲ", "T": "ㅆ", "O": "ㅒ", "P": "ㅖ"}
_초성 = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
_중성 = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
_종성 = ["", "ㄱ", "ㄲ", "ㄳ", "ㄴ", "ㄵ", "ㄶ", "ㄷ", "ㄹ", "ㄺ", "ㄻ", "ㄼ", "ㄽ", "ㄾ", "ㄿ", "ㅀ",
        "ㅁ", "ㅂ", "ㅄ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"]
_겹모음 = {"ㅗㅏ": "ㅘ", "ㅗㅐ": "ㅙ", "ㅗㅣ": "ㅚ", "ㅜㅓ": "ㅝ", "ㅜㅔ": "ㅞ", "ㅜㅣ": "ㅟ", "ㅡㅣ": "ㅢ"}
_겹받침 = {"ㄱㅅ": "ㄳ", "ㄴㅈ": "ㄵ", "ㄴㅎ": "ㄶ", "ㄹㄱ": "ㄺ", "ㄹㅁ": "ㄻ", "ㄹㅂ": "ㄼ", "ㄹㅅ": "ㄽ",
         "ㄹㅌ": "ㄾ", "ㄹㅍ": "ㄿ", "ㄹㅎ": "ㅀ", "ㅂㅅ": "ㅄ"}


def 영타_한글(문자열):
    """영문 상태로 친 글자를 두벌식 한글로 바꿈. 알파벳이 아닌 글자는 그대로 둠."""
    자모 = [_자판.get(ch, _자판.get(ch.lower(), ch)) for ch in 문자열]
    모음 = lambda x: x in _중성
    자음 = lambda x: x in _초성
    결과, i, n = [], 0, len(자모)
    while i < n:
        c = 자모[i]
        if 자음(c) and i + 1 < n and 모음(자모[i + 1]):
            초, 중 = c, 자모[i + 1]
            i += 2
            if i < n and (중 + 자모[i]) in _겹모음:
                중 = _겹모음[중 + 자모[i]]
                i += 1
            종 = ""
            if i < n and 자모[i] in _종성 and not (i + 1 < n and 모음(자모[i + 1])):
                종 = 자모[i]
                i += 1
                if i < n and (종 + 자모[i]) in _겹받침 and not (i + 1 < n and 모음(자모[i + 1])):
                    종 = _겹받침[종 + 자모[i]]
                    i += 1
            결과.append(chr(0xAC00 + (_초성.index(초) * 21 + _중성.index(중)) * 28 + _종성.index(종)))
        elif 모음(c):
            if i + 1 < n and (c + 자모[i + 1]) in _겹모음:
                c = _겹모음[c + 자모[i + 1]]
                i += 1
            결과.append(c)
            i += 1
        else:
            결과.append(c)
            i += 1
    return "".join(결과)
