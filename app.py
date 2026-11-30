# -*- coding: utf-8 -*-
"""
매도 신호 판단기 - 웹 화면 버전
실행: 매도신호_웹.bat 더블클릭  (또는  streamlit run app.py)
판단 기준과 계산은 sell_check.py 를 그대로 사용합니다.
"""
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
import streamlit.components.v1 as components
import json

import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 같은 폴더의 sell_check.py 사용
import sell_check as sc
import watchlist as wl
import wyckoff as wy

st.set_page_config(page_title="매매 신호 판단기", page_icon="📊", layout="centered")


def 꽉차게(함수, *args, **kwargs):
    """Streamlit 버전에 상관없이 가로로 꽉 채워 표시 (새 버전: width, 옛 버전: use_container_width)"""
    try:
        return 함수(*args, width="stretch", **kwargs)
    except TypeError:
        return 함수(*args, use_container_width=True, **kwargs)


# ─────────────────────────────────────────────
# 데이터 (10분간 캐시)
# ─────────────────────────────────────────────
@st.cache_data(ttl=3600, show_spinner=False)
def 종목목록():
    return sc.종목목록()


@st.cache_data(ttl=600, show_spinner=False)
def 주가(코드):
    return sc.주가_불러오기(코드)


@st.cache_data(ttl=3600, show_spinner=False)
def 시장구분(코드):
    return sc.시장_구분(코드)


@st.cache_data(ttl=600, show_spinner=False)
def 지수(시장):
    return sc.지수_불러오기(시장)


# ─────────────────────────────────────────────
# 실시간 시세 (네이버 증권 실시간 API — 지연 없음, 여러 종목 한 번에)
#   관심종목 목록 · 코스피/코스닥 지수 줄에 사용. 실패하면 위의 일봉 데이터로 대신 표시
# ─────────────────────────────────────────────
_실시간_URL = "https://polling.finance.naver.com/api/realtime/domestic/{}/{}"


def _숫자(v):
    try:
        return float(str(v).replace(",", ""))
    except (TypeError, ValueError):
        return None


@st.cache_data(ttl=6, show_spinner=False)   # 갱신주기(7초)보다 짧게: 매번 새 값, 같은 6초 안 여러 사용자는 한 번만 요청
def 실시간시세(종류, 코드들):
    """종류: "stock" 또는 "index", 코드들: 튜플
    → {코드: (현재가, 대비, 등락률%, 거래량, NXT여부)}
    NXT 프리마켓(08:00~08:50)·애프터마켓(15:30~20:00) 거래 중이면 NXT 가격으로 돌려줌 (대비·등락률은 전일 종가 기준)"""
    import requests
    결과 = {}
    코드들 = list(코드들)
    for i in range(0, len(코드들), 30):
        r = requests.get(_실시간_URL.format(종류, ",".join(코드들[i:i + 30])), timeout=5,
                         headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        for x in r.json().get("datas", []):
            현재 = _숫자(x.get("closePriceRaw") or x.get("closePrice"))
            if 현재 is None:
                continue
            대비 = abs(_숫자(x.get("compareToPreviousClosePriceRaw") or x.get("compareToPreviousClosePrice")) or 0)
            등락률 = abs(_숫자(x.get("fluctuationsRatioRaw") or x.get("fluctuationsRatio")) or 0)
            방향 = str((x.get("compareToPreviousPrice") or {}).get("code", "3"))
            부호 = 1 if 방향 in ("1", "2") else (-1 if 방향 in ("4", "5") else 0)
            거래량 = _숫자(x.get("accumulatedTradingVolumeRaw") or x.get("accumulatedTradingVolume")) or 0
            넥스트 = False
            o = x.get("overMarketPriceInfo") or {}
            # 거래량: 영웅문 통합시세처럼 정규장(KRX) + NXT 합계 (같은 날짜끼리만 합침)
            o거래량 = _숫자(o.get("accumulatedTradingVolumeRaw") or o.get("accumulatedTradingVolume"))
            if o거래량:
                krx날 = str(x.get("localTradedAt", ""))[:10]
                nxt날 = str(o.get("localTradedAt", ""))[:10]
                if nxt날 == krx날:
                    거래량 += o거래량
                elif nxt날 > krx날:          # 프리마켓: 정규장 값은 아직 전날 것 → 오늘 NXT 거래량만
                    거래량 = o거래량
            if o.get("overMarketStatus") == "OPEN" and o.get("tradingSessionType") not in (None, "REGULAR_MARKET"):
                o현재 = _숫자(o.get("overPrice"))
                if o현재:
                    현재, 넥스트 = o현재, True
                    대비 = abs(_숫자(o.get("compareToPreviousClosePrice")) or 0)
                    등락률 = abs(_숫자(o.get("fluctuationsRatio")) or 0)
                    방향 = str((o.get("compareToPreviousPrice") or {}).get("code", "3"))
                    부호 = 1 if 방향 in ("1", "2") else (-1 if 방향 in ("4", "5") else 0)
            결과[x.get("itemCode")] = (현재, 부호 * 대비, 부호 * 등락률, 거래량, 넥스트)
    return 결과


def _장중():
    """평일 08:00~20:00 (정규장 + NXT 거래시간) 이면 True"""
    지금 = pd.Timestamp.now(tz="Asia/Seoul")
    return 지금.weekday() < 5 and "08:00" <= 지금.strftime("%H:%M") <= "20:00"


갱신주기 = 7 if _장중() else 60   # 관심종목 · 지수 자동 갱신 간격(초) — 네이버 권장 간격(pollingInterval 7초)


def _자동갱신(주기):
    """st.fragment(run_every=...) — 이 부분만 주기적으로 다시 그림 (옛 Streamlit이면 그냥 한 번)"""
    조각 = getattr(st, "fragment", None)
    if 조각 is None:
        return lambda f: f
    return 조각(run_every=주기)


def _앱_다시():
    try:
        st.rerun(scope="app")
    except TypeError:
        st.rerun()


@st.cache_data(ttl=600, show_spinner=False)
def 긴주가(코드):
    """그래프용 10년치 일봉 (3년·10년 그래프를 볼 때만 불러옴)"""
    import FinanceDataReader as fdr
    시작 = (pd.Timestamp.today() - pd.Timedelta(days=365 * 10 + 200)).strftime("%Y-%m-%d")
    df = fdr.DataReader(코드, 시작)[["Open", "High", "Low", "Close", "Volume"]]
    df = df[(df["Volume"] > 0) & (df["Close"] > 0)]
    df.index = pd.to_datetime(df.index)
    return df


def 후보찾기(입력):
    """종목 후보와, 영문 자판으로 친 것을 한글로 바꿨다면 바꾼 글자를 함께 돌려줌"""
    결과 = _후보찾기(입력)
    한글없음 = not any("가" <= ch <= "힣" or "ㄱ" <= ch <= "ㅣ" for ch in 입력)
    if 결과 or not 한글없음 or not any(ch.isalpha() for ch in 입력):
        return 결과, None
    for 변환 in dict.fromkeys([sc.영타_한글(입력), sc.영타_한글(입력.lower())]):
        if 변환 != 입력:
            r = _후보찾기(변환)
            if r:
                return r, 변환
    return [], None


def _후보찾기(입력):
    입력 = 입력.strip()
    목록 = 종목목록()
    if 입력.isdigit() and len(입력) == 6:
        return [(c, n) for c, n in 목록 if c == 입력] or [(입력, 입력)]
    정리 = lambda s: s.replace(" ", "").upper()
    정확 = [(c, n) for c, n in 목록 if 정리(n) == 정리(입력)]
    if 정확:
        return 정확[:1]
    return [(c, n) for c, n in 목록 if 정리(입력) in 정리(n)]


# ─────────────────────────────────────────────
# 신호 알림 메일 (관심종목은 watchlist.py, 발송은 notify.py + GitHub Actions)
# ─────────────────────────────────────────────
def 알림_가능(사용자):
    return "@" in str(사용자)


def 알림설정(사용자, 새로=False):
    """이 사람의 알림 설정 (불러오기 실패면 None)"""
    ss = st.session_state
    if 새로 or "알림_data" not in ss:
        try:
            ss["알림_data"], ss["알림_오류"] = wl.불러오기(), None
        except Exception as ex:
            ss["알림_data"], ss["알림_오류"] = None, str(ex)
    d = ss["알림_data"]
    return None if d is None else wl.내설정(d, 사용자)


def 알림_바꾸기(사용자, 함수):
    try:
        st.session_state["알림_data"] = wl.바꾸기(사용자, 함수)
        return True
    except Exception as ex:
        st.error(f"알림 설정을 저장하지 못했습니다 ({ex}). 잠시 뒤 다시 시도하세요.")
        return False


def 알림_버튼(코드, 이름):
    """종목 결과 위에 [🔔 메일 받기 / 🔕 알림 끄기] 버튼"""
    if not 알림_가능(사용자):
        return
    설정 = 알림설정(사용자)
    if 설정 is None:
        return
    등록됨 = 코드 in 설정["종목"]
    if st.button("🔕 이 종목 알림 끄기" if 등록됨 else "🔔 이 종목 신호가 뜨면 메일 받기", key=f"알림_{코드}"):
        def 고치기(s):
            if 등록됨:
                s["종목"].pop(코드, None)
            else:
                s["종목"][코드] = 이름
        if 알림_바꾸기(사용자, 고치기):
            st.rerun()
    if 등록됨:
        st.caption(f"🔔 알림 등록됨 — 신호가 새로 뜨면 장 마감 후 **{사용자}** 로 메일을 보냅니다.")


def 내_알림_종목():
    if not 알림_가능(사용자):
        return
    설정 = 알림설정(사용자)
    개수 = len(설정["종목"]) if 설정 else 0
    with st.expander(f"🔔 내 알림 종목 ({개수}개)"):
        if 설정 is None:
            st.error(f"알림 목록을 불러오지 못했습니다 ({st.session_state.get('알림_오류')}).")
            if st.button("다시 불러오기", key="알림_다시"):
                알림설정(사용자, 새로=True)
                st.rerun()
            return
        st.caption(f"평일 장 마감 후(오후 4시 40분쯤) **신호가 새로 뜬 종목만** {사용자} 로 메일을 보냅니다. "
                   "종목은 위에서 검색한 뒤 '🔔 이 종목 신호가 뜨면 메일 받기'를 눌러 추가하세요.")
        if not wl.사용가능():
            st.caption("⚠️ 저장소 설정(gist_token)이 없어 이 PC에만 저장되고, 메일은 발송되지 않습니다.")
        c1, c2 = st.columns(2)
        매수 = c1.checkbox("🔵 매수 신호 받기", value=설정["매수"], key="알림_매수")
        매도 = c2.checkbox("🔴 매도 신호 받기", value=설정["매도"], key="알림_매도")
        if (매수, 매도) != (설정["매수"], 설정["매도"]):
            def 고치기(s):
                s["매수"], s["매도"] = 매수, 매도
            if 알림_바꾸기(사용자, 고치기):
                st.rerun()
        if not 설정["종목"]:
            st.write("아직 등록한 종목이 없습니다.")
        for 코드, 이름 in sorted(설정["종목"].items(), key=lambda x: x[1]):
            a, b = st.columns([4, 1])
            a.markdown(f"**{이름}** <span style='color:#888'>({코드})</span>", unsafe_allow_html=True)
            if b.button("빼기", key=f"빼기_{코드}"):
                if 알림_바꾸기(사용자, lambda s, c=코드: s["종목"].pop(c, None)):
                    st.rerun()


# ─────────────────────────────────────────────
# 관심종목 (첫 화면에 영웅문 관심종목창처럼 시세 목록으로 펼쳐 보여줌)
#   저장: 알림 종목과 같은 저장소(watchlist.py)의 "관심" 항목 — 로그인한 사람별, 등록 순서 유지
# ─────────────────────────────────────────────
def 관심_목록():
    설정 = 알림설정(사용자) if 사용자 else None
    return None if 설정 is None else dict(설정["관심"])


def 관심_버튼(코드, 이름):
    """종목 결과 위에 [⭐ 관심종목에 추가 / ☆ 관심종목에서 빼기] 버튼"""
    관심 = 관심_목록()
    if 관심 is None:
        return
    있음 = 코드 in 관심
    if st.button("☆ 관심종목에서 빼기" if 있음 else "⭐ 관심종목에 추가", key=f"관심_{코드}"):
        def 고치기(s):
            if 있음:
                s["관심"].pop(코드, None)
            else:
                s["관심"][코드] = 이름
        if 알림_바꾸기(사용자, 고치기):
            st.rerun()


def _관심_보기(코드):
    """목록에서 종목을 누르면 아래에 그 종목 판단 화면을 보여줌"""
    st.session_state["검색"] = [코드]
    st.session_state["관심_선택"] = 코드
    st.session_state["_앱_다시"] = True


def _관심_모두보기(코드들):
    st.session_state["검색"] = list(코드들)
    st.session_state["관심_선택"] = None


def _관심_빼기(코드):
    알림_바꾸기(사용자, lambda s: s["관심"].pop(코드, None))
    st.session_state["_앱_다시"] = True


def _관심_옮기기(코드, 방향):
    def 고치기(s):
        k = list(s["관심"].items())
        i = [c for c, _ in k].index(코드)
        j = i + 방향
        if 0 <= j < len(k):
            k[i], k[j] = k[j], k[i]
            s["관심"] = dict(k)
    알림_바꾸기(사용자, 고치기)


def _키_컨테이너(key):
    try:
        return st.container(key=key)
    except TypeError:            # 아주 옛 Streamlit
        return st.container()


def _글자버튼(라벨, **kw):
    try:
        return st.button(라벨, type="tertiary", **kw)
    except Exception:
        return st.button(라벨, **kw)


def 관심_시세(코드들):
    """({코드: 시세값 튜플 또는 None}, NXT 가격인 코드 집합) — 실시간 우선, 안 되면 일봉 데이터"""
    try:
        실시간 = 실시간시세("stock", tuple(코드들))
    except Exception:
        실시간 = {}
    결과 = {}
    for 코드 in 코드들:
        try:
            결과[코드] = _시세튜플(*실시간[코드][:4]) if 코드 in 실시간 else 시세값(주가(코드))
        except Exception:
            결과[코드] = None
    return 결과, {c for c in 코드들 if c in 실시간 and 실시간[c][4]}


def 지수_시세(시장):
    try:
        t = 실시간시세("index", ("KOSPI", "KOSDAQ")).get(시장)
        if t:
            return _시세튜플(*t[:4])
    except Exception:
        pass
    return 시세값(지수(시장))


def 지수_줄():
    """관심종목 목록 맨 아래 한 줄: 코스피 · 코스닥 현재 지수, 등락, 등락% (영웅문 하단 지수 표시처럼)"""
    칸들 = []
    for 시장, 이름 in (("KOSPI", "코스피"), ("KOSDAQ", "코스닥")):
        try:
            현재, 대비, 등락률, _, 색, 기호 = 지수_시세(시장)
            칸들.append(
                f"<div style='display:flex;align-items:baseline;justify-content:center;gap:6px;"
                f"white-space:nowrap;min-width:0'>"
                f"<span style='font-size:clamp(11px,3.3vw,14px);font-weight:700'>{이름}</span>"
                f"<span style='font-size:clamp(13px,3.9vw,17px);font-weight:700;color:{색}'>{현재:,.2f}</span>"
                f"<span style='font-size:clamp(10px,3.1vw,13px);color:{색};line-height:1.15;text-align:right'>"
                f"{기호}{abs(대비):,.2f}<br><span style='font-size:clamp(11px,3.5vw,15px)'>{등락률:+.2f}%</span></span></div>")
        except Exception:
            칸들.append(f"<div style='text-align:center;color:#888;font-size:13px'>{이름} -</div>")
    st.markdown(
        "<div style='display:grid;grid-template-columns:1fr 1px 1fr;align-items:center;gap:0 6px;"
        "border-top:1px solid rgba(128,128,128,.3);border-bottom:1px solid rgba(128,128,128,.3);"
        "background:rgba(128,128,128,.06);padding:5px 2px;margin:4px 0 8px'>"
        f"{칸들[0]}<div style='background:rgba(128,128,128,.3);height:2.2em'></div>{칸들[1]}</div>",
        unsafe_allow_html=True)


@_자동갱신(갱신주기)
def _관심_시세판():
    """관심종목 시세 줄 + 지수 줄 — 갱신주기(초)마다 이 부분만 새로 그림"""
    if st.session_state.pop("_앱_다시", False) and hasattr(st, "fragment"):
        _앱_다시()      # 종목을 눌렀거나 뺐으면 아래 판단 화면까지 전체를 다시 그림
    관심 = 관심_목록() or {}
    if not 관심:
        return
    편집 = st.session_state.get("관심_편집", False)
    알림종목 = (알림설정(사용자) or {"종목": {}})["종목"]
    선택 = st.session_state.get("관심_선택")
    with _키_컨테이너("watchlist_box"):
        # 편집할 때는 거래량 칸 대신 ↑ ↓ ✕ 버튼 (휴대폰 한 줄 유지)
        비율 = [1.5, 1, 1.05] + ([0.45, 0.45, 0.45] if 편집 else [1.25])
        머리 = st.columns(비율, vertical_alignment="bottom")
        for 칸, 글 in zip(머리, ["종목명", "현재가", "등락(대비)"] + (["순서", "", "빼기"] if 편집 else ["거래량"])):
            칸.markdown(f"<div class='wl-h'>{글}</div>", unsafe_allow_html=True)
        목록 = list(관심.items())
        시세들, nxt = 관심_시세([c for c, _ in 목록])
        for i, (코드, 이름) in enumerate(목록):
            칸 = st.columns(비율, vertical_alignment="center")
            with 칸[0]:
                표시 = ("▶ " if 코드 == 선택 else "") + 이름 + (" 🔔" if 코드 in 알림종목 else "")
                _글자버튼(표시, key=f"관심보기_{코드}", on_click=_관심_보기, args=(코드,),
                         help=f"{이름}({코드}) 매수·매도 판단 보기")
                칸[0].markdown(f"<div class='wl-code'>{코드}</div>", unsafe_allow_html=True)
            try:
                현재, 대비, 등락률, 거래량, 색, 기호 = 시세들[코드]
                표 = "<div class='wl-code' style='text-align:center'>NXT</div>" if 코드 in nxt else ""
                칸[1].markdown(f"<div class='wl-v' style='color:{색}'>{현재:,.0f}{표}</div>",
                              unsafe_allow_html=True)
                칸[2].markdown(f"<div class='wl-v' style='color:{색}'>{기호}{abs(대비):,.0f}"
                              f"<div class='wl-s'>{등락률:+.2f}%</div></div>", unsafe_allow_html=True)
                if not 편집:
                    칸[3].markdown(f"<div class='wl-v'>{거래량:,.0f}</div>", unsafe_allow_html=True)
            except Exception:
                칸[1].markdown("<div class='wl-v' style='color:#888'>-</div>", unsafe_allow_html=True)
                칸[2].markdown("<div class='wl-v' style='color:#888'>-</div>", unsafe_allow_html=True)
                if not 편집:
                    칸[3].markdown("<div class='wl-v' style='color:#888'>불러오기 실패</div>",
                                  unsafe_allow_html=True)
            if 편집:
                a, b, c = 칸[3], 칸[4], 칸[5]
                a.button("↑", key=f"관심위_{코드}", on_click=_관심_옮기기, args=(코드, -1),
                             disabled=i == 0, help="위로")
                b.button("↓", key=f"관심아래_{코드}", on_click=_관심_옮기기, args=(코드, 1),
                             disabled=i == len(목록) - 1, help="아래로")
                c.button("✕", key=f"관심빼기_{코드}", on_click=_관심_빼기, args=(코드,),
                             help="관심종목에서 빼기")
    지수_줄()
    st.caption(f"🕒 {pd.Timestamp.now(tz='Asia/Seoul'):%H:%M:%S} 기준 · 실시간 시세 "
               + ("· NXT = 넥스트레이드 시간외 가격 " if nxt else "")
               + f"({갱신주기}초마다 자동 갱신)")


def 관심종목_화면():
    """첫 화면 맨 위: ⭐ 관심종목 시세 목록 (처음부터 펼쳐져 있음)
    한 줄 = 종목명(코드) | 현재가 | 등락(대비) | 거래량 — 휴대폰에서도 한 줄.
    종목명을 누르면 아래에 그 종목 판단 화면이 열림."""
    관심 = 관심_목록()
    if 관심 is None:
        if 사용자 and st.session_state.get("알림_오류"):
            st.caption(f"⭐ 관심종목을 불러오지 못했습니다 ({st.session_state['알림_오류']}).")
        return
    with st.expander(f"⭐ 관심종목 ({len(관심)})", expanded=True):
        if not 관심:
            st.caption("아직 관심종목이 없습니다. 아래에서 종목을 검색한 뒤 "
                       "**⭐ 관심종목에 추가**를 누르면 다음부터 여기서 바로 볼 수 있어요.")
            return
        _관심_시세판()
        a, b = st.columns(2)
        with a:
            꽉차게(st.button, "📋 모두 판단 보기", key="관심_모두", on_click=_관심_모두보기, args=(list(관심),))
        b.toggle("✏️ 편집 (순서·빼기)", key="관심_편집")
        st.caption("종목명을 누르면 아래에 매수·매도 판단이 열립니다. 🔔 = 신호 메일 받는 종목")


# ─────────────────────────────────────────────
# 판정
# ─────────────────────────────────────────────
def 판정하기(df, 오늘, 신호날):
    """화면에 보여줄 판정 결과를 dict 로 돌려줌"""
    원 = sc.원
    if 신호날 is None:
        충족수 = sum(bool(오늘[k]) for k in ("조건1", "조건2", "조건3"))
        설명 = [f"세 조건 중 **{충족수}개** 충족했습니다 (세 개 모두 충족해야 신호).",
              f"최근 {sc.신호_찾는_기간}거래일 안에도 신호가 나온 날이 없습니다."]
        if 오늘["조건1"] and not 오늘["조건2"]:
            설명.append("다만 이미 많이 오른 상태이니, 거래량이 갑자기 터지는지 지켜보세요.")
        return dict(등급="안전", 제목="매도 신호 없음", 설명=설명, 기준일=오늘, 이후=None)

    i, r = 신호날
    상태 = sc.매도_단계(df, 신호날)
    지난날, 이후, 단계 = 상태["지난날"], 상태["이후"], 상태["단계"]
    d = f"{r['날짜']:%m월 %d일}"

    if 단계 == "확인완료":
        return dict(등급="매도", 제목="강한 신호 + 확인 완료", 기준일=r, 이후=이후, 설명=[
            f"{d}에 **강한 신호**가 나왔고(바닥 대비 +100% 이상 올랐거나, 그날 오르지도 못하고 아래쪽에서 끝남), "
            f"{상태['이탈일']:%m월 %d일}에 그날 저가({원(r['저가'])})를 깼습니다.",
            "큰 거래량 싸움에서 파는 쪽이 이겼다는 뜻입니다. 백테스트에서 이 경우 60일 뒤 **떨어진 확률 63%**"
            "(그냥 많이 오른 날 47%), 중앙값 **-6%**였습니다" +
            (" — 특히 **다음 날 바로** 깨진 경우가 가장 강했습니다(떨어진 확률 65%)." if 상태["다음날이탈"] else "."),
            "👉 **룰대로라면 절반 이상 매도할 때입니다.** (효과는 20~60일 정도였고 120일 뒤엔 차이가 줄었습니다)"])
    if 단계 == "무효":
        return dict(등급="무효", 제목="신호 무효 — 오히려 고가를 넘어섰음", 기준일=r, 이후=이후, 설명=[
            f"{d}에 신호가 나왔지만, 이후 그날 고가({원(r['고가'])})를 넘어섰습니다.",
            "큰 거래량을 소화하고 다시 오르는 모습입니다. 백테스트에서 이런 경우는 60일 뒤 "
            "평균 +35%, 떨어진 확률 33%로 강했습니다. 신호는 무시해도 됩니다."])
    if 단계 == "보통":
        깼음 = 상태["이탈일"] is not None
        return dict(등급="관망", 제목="보통 강도 신호 — 매도 근거 약함", 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 맞았지만 **보통 강도** 신호입니다 "
            f"(바닥 대비 +{sc.강한신호_상승기준*100:.0f}% 미만, 그날 종가도 확실히 약하지 않음)." +
            (f" 이후 {상태['이탈일']:%m월 %d일}에 그날 저가를 깼습니다." if 깼음 else ""),
            "백테스트에서 이런 신호는 저가를 깨도 60일 뒤 **평균 +17%, 떨어진 확률 41%**로 "
            "오히려 더 오른 경우가 많았습니다. 그래서 **매도 판정을 내지 않습니다.**",
            "다만 이미 많이 오른 상태이니, 더 큰 거래량이 터지는 날을 지켜보세요."])
    if 단계 == "확인중":
        남은 = sc.확인_기간 - 지난날
        return dict(등급="주의", 제목="강한 신호 발생, 확인 중", 기준일=r, 이후=이후, 설명=[
            f"{d}에 **강한 신호**가 나왔습니다 (바닥 대비 +100% 이상 올랐거나, 그날 오르지도 못하고 아래쪽에서 끝남).",
            f"백테스트에서 신호만으로는 효과가 없었고, **{sc.확인_기간}일 안에 그날 저가를 깼을 때만** 의미가 있었습니다.",
            f"👉 **앞으로 {남은}거래일 동안 종가가 {원(r['저가'])} 아래로 내려가면 매도.**"])
    return dict(등급="관망", 제목="강한 신호였지만 저가를 지켰음", 기준일=r, 이후=이후, 설명=[
        f"{d}에 신호가 나왔지만 {sc.확인_기간}일 동안 저가를 지켰습니다.",
        "백테스트에서는 이런 경우 60일 뒤 중앙값 +12%로 오히려 더 올랐고, **나중에 저가를 깨는 것도 의미가 없었습니다.** "
        "이 신호는 끝난 것으로 보면 됩니다."])


def 판정하기_매수(df, 오늘, 신호날, 시장=None):
    """시장: sc.시장_상황() 결과 + 이름 (신호일 기준). 없으면 시장 필터 생략"""
    원 = sc.원
    if 신호날 is None:
        충족수 = sum(bool(오늘[k]) for k in ("조건1", "조건2", "조건3"))
        설명 = [f"세 조건 중 **{충족수}개** 충족했습니다 (세 개 모두 충족해야 신호).",
              f"최근 {sc.신호_찾는_기간}거래일 안에도 신호가 나온 날이 없습니다."]
        if 오늘["조건1"]:
            설명.append("이미 많이 떨어진 상태입니다. **거래량이 터지면서 더 안 빠지는 날**이 오는지 지켜보세요. "
                      "그 전에 사는 건 '떨어지는 칼날 잡기'가 될 수 있습니다.")
            return dict(등급="관심", 제목="많이 떨어졌지만 아직 신호 없음", 설명=설명, 기준일=오늘, 이후=None)
        return dict(등급="없음", 제목="매수 신호 없음", 설명=설명, 기준일=오늘, 이후=None)

    i, r = 신호날
    상태 = sc.매수_단계(df, 신호날, 시장)
    이후, 단계 = 상태["이후"], 상태["단계"]
    현재 = df["Close"].iloc[-1]
    변화 = 현재 / r["종가"] - 1
    d = f"{r['날짜']:%m월 %d일}"
    저가 = 원(r["저가"])
    시장이름 = 시장.get("이름", "시장") if 시장 else "시장"

    if 단계 == "시장강세" and 시장.get("고점대비", 0) <= sc.시장급락_기준:
        return dict(등급="매수·주의", 제목="시장이 이제 막 빠지기 시작한 때", 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았습니다. 그날 {시장이름} 지수는 6개월 고점 대비 **{sc.퍼센트(시장['고점대비'])}**로 "
            f"크게 빠졌지만, 아직 {sc.시장필터_기간}일 평균선 위였습니다 (하락이 막 시작된 단계).",
            "백테스트에서 이런 경우는 건수가 적고 성과가 들쭉날쭉했습니다. 시장 하락이 더 이어지면 함께 빠질 수 있습니다.",
            f"👉 서두르지 말고, 지수가 {sc.시장필터_기간}일 평균선 아래로 내려간 뒤 다시 나오는 신호를 기다리세요."])
    if 단계 == "시장강세":
        return dict(등급="매수·주의", 제목="시장은 멀쩡한데 이 종목만 폭락", 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았지만, 그날 {시장이름} 지수는 {sc.시장필터_기간}일 평균선 **위**(시장 강세)였습니다.",
            "시장 전체가 괜찮은데 이 종목만 크게 빠졌다면 **회사 자체의 악재**일 가능성이 큽니다.",
            "백테스트에서 이런 신호는 60일 뒤 중앙값 **-11%**, 오른 확률 **38%**로 오히려 손해였습니다.",
            "👉 **이 신호만 보고 사지 마세요.** 하락 이유(뉴스·공시)를 먼저 확인하세요."])
    if 단계 == "시장약세":
        return dict(등급="매수·주의", 제목="시장이 크게 빠진 때가 아님", 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았고 {시장이름} 지수도 {sc.시장필터_기간}일 평균선 아래였지만, "
            f"지수가 6개월 고점보다 **{sc.퍼센트(시장['고점대비'])}**만 빠진 상태였습니다 "
            f"(기준 {sc.퍼센트(sc.시장급락_기준)} 이하).",
            "이렇게 시장이 '어정쩡하게' 약할 때 나온 신호는 백테스트에서 60일 뒤 오른 확률 **41–44%**로, "
            "그냥 많이 떨어진 종목을 산 것보다도 못했습니다.",
            "👉 이 신호만 보고 사지 말고, 시장이 더 크게 흔들리는지 지켜보세요."])

    시장말 = (f"그날 {시장이름} 지수는 6개월 고점 대비 **{sc.퍼센트(시장['고점대비'])}**로 시장 전체가 크게 빠진 상태였습니다. "
            "모두가 겁먹고 던질 때 나온 신호로, 백테스트에서 성과가 좋았던 유형입니다 "
            "(60일 뒤 평균 +24%, 오른 확률 72%)." if 시장 else None)
    if 단계 == "2차매수":
        설명 = [f"{d} 매수 신호 뒤 {상태['지난날']}거래일째인 오늘, 종가({원(현재)})가 신호일 저가({저가}) **아래로 처음 내려왔습니다.**",
              "겁나 보이지만 백테스트에서는 **이렇게 내려온 날 산 경우가 신호일에 산 것보다 성과가 좋았습니다** "
              "(60일 뒤 오른 확률 81%, 신호일에 샀다면 69%).",
              "👉 나눠 사기로 했다면 **나머지 절반을 살 때**입니다."]
        if 시장말:
            설명.insert(1, 시장말)
        return dict(등급="매수", 제목="2차 매수 기회 (신호일 저가 아래로 내려옴)", 기준일=r, 이후=이후, 설명=설명)

    설명 = [f"{d}에 세 조건이 모두 맞았습니다. 큰손이 쏟아지는 물량을 받아냈을 가능성이 있는 날입니다.",
          f"신호일 종가 {원(r['종가'])} → 현재 {원(현재)} ({sc.퍼센트(변화)})"]
    if 시장말:
        설명.append(시장말)
    if 단계 == "2차지남":
        설명.append(f"{상태['이탈일']:%m월 %d일}에 종가가 신호일 저가 아래({원(상태['이탈가'])})로 내려왔었습니다 — "
                  "백테스트상 그날이 **2차 매수 기회**였습니다.")
    elif 상태["남은날"] > 0:
        설명.append(f"👉 **절반만 먼저 사세요.** 앞으로 {상태['남은날']}거래일 안에 종가가 신호일 저가 **{저가}** 아래로 "
                  "내려오면 그날 나머지 절반을 사는 게 과거에 더 좋았습니다 (신호 뒤 이렇게 내려온 경우가 약 절반).")
    else:
        설명.append(f"신호 뒤 {sc.추가매수_기간}거래일 동안 저가를 지켰습니다. 2차 매수 기회는 없었던 신호입니다.")
    if 변화 >= 0.15:
        설명.append("⚠️ 신호 이후 **이미 많이 올랐습니다.** 지금 따라 사면 신호일에 산 것과 결과가 다를 수 있어요.")
    설명.append("백테스트에서는 신호 직후 며칠은 흔들렸고(5일 뒤 오른 확률 44%), 20–120일 뒤에 성과가 났습니다. "
              "중간에 신호일 종가보다 **15% 안팎 더 빠지는 일이 흔했으니**(절반의 경우) 감당할 만큼만 사세요.")
    return dict(등급="매수", 제목="매수 신호 발생", 기준일=r, 이후=이후, 설명=설명)


def 조건_카드_매수(r):
    p = sc.퍼센트
    st.markdown(f"#### 세 가지 조건  <span style='font-size:14px;color:#888'>"
                f"({r['날짜']:%Y-%m-%d} 기준)</span>", unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    표 = lambda ok: "✅ 충족" if ok else "❌ 아님"
    with c1:
        st.markdown(f"**① 한참 떨어졌나?**\n\n### {표(r['조건1'])}")
        st.caption(f"6개월 최고가 대비 **{p(r['하락률'])}** (기준 {p(sc.고점대비_하락기준)})\n\n"
                   f"20일 평균가 대비 **{p(r['이격률'])}** (기준 {p(sc.이평선_하락이격기준)})\n\n둘 중 하나만 맞으면 충족")
    with c2:
        st.markdown(f"**② 거래량 폭발?**\n\n### {표(r['조건2'])}")
        st.caption(f"평소의 **{r['거래량배수']:.1f}배** (기준 {sc.매수_거래량_배수기준:.0f}배)\n\n"
                   f"하락 시작 후 최대: **{'예' if r['하락후최대'] else '아니오'}**\n\n둘 다 맞아야 충족")
    with c3:
        위치 = "고가 근처" if r["종가위치"] > 0.7 else ("저가 근처" if r["종가위치"] < 0.3 else "중간")
        st.markdown(f"**③ 더 안 빠졌나?**\n\n### {표(r['조건3'])}")
        st.caption(f"그날 등락률 **{p(r['등락률'])}** (기준 {p(sc.안빠짐_등락기준)} 이상)\n\n"
                   f"종가 위치: **{위치}** ({r['종가위치'] * 100:.0f}%)\n\n둘 중 하나만 맞으면 충족")


색 = {"안전": ("#e8f5e9", "#2e7d32", "🟢"), "무효": ("#e8f5e9", "#2e7d32", "🟢"),
     "관망": ("#fff8e1", "#b26a00", "🟡"), "주의": ("#fff3e0", "#e65100", "🟠"),
     "매도": ("#ffebee", "#c62828", "🔴"),
     "없음": ("#f5f5f5", "#616161", "⚪"), "관심": ("#fff8e1", "#b26a00", "🟡"),
     "매수": ("#e3f2fd", "#1565c0", "🔵"), "매수·주의": ("#fff3e0", "#e65100", "🟠")}


def 판정_상자(결과):
    배경, 글자, 아이콘 = 색[결과["등급"]]
    st.markdown(
        f"""<div style="background:{배경};border-left:6px solid {글자};
        padding:18px 20px;border-radius:8px;margin:8px 0 4px 0">
        <div style="font-size:15px;color:{글자};font-weight:600">판정</div>
        <div style="font-size:30px;font-weight:800;color:{글자};line-height:1.3">
        {아이콘} {결과['등급']}</div>
        <div style="font-size:17px;color:#333;margin-top:2px">{결과['제목']}</div></div>""",
        unsafe_allow_html=True)
    for 줄 in 결과["설명"]:
        st.markdown(줄)


def 조건_카드(r):
    p = sc.퍼센트
    st.markdown(f"#### 세 가지 조건  <span style='font-size:14px;color:#888'>"
                f"({r['날짜']:%Y-%m-%d} 기준)</span>", unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    표 = lambda ok: "✅ 충족" if ok else "❌ 아님"
    with c1:
        st.markdown(f"**① 한참 올랐나?**\n\n### {표(r['조건1'])}")
        st.caption(f"6개월 최저가 대비 **{p(r['상승률'])}** (기준 {p(sc.바닥대비_상승기준)})\n\n"
                   f"20일 평균가 대비 **{p(r['이격률'])}** (기준 {p(sc.이평선_이격기준)})\n\n둘 중 하나만 넘으면 충족")
    with c2:
        st.markdown(f"**② 역대급 거래량?**\n\n### {표(r['조건2'])}")
        st.caption(f"평소의 **{r['거래량배수']:.1f}배** (기준 {sc.거래량_배수기준:.0f}배)\n\n"
                   f"상승 시작 후 최대: **{'예' if r['상승후최대'] else '아니오'}**\n\n둘 다 맞아야 충족" +
                   ("\n\n⚠️ 최근 액면분할 등으로 거래량 비교가 왜곡될 수 있어 판단하지 않았습니다."
                    if r.get("거래량왜곡") else ""))
    with c3:
        위치 = "고가 근처" if r["종가위치"] > 0.7 else ("저가 근처" if r["종가위치"] < 0.3 else "중간")
        st.markdown(f"**③ 제자리에서 멈췄나?**\n\n### {표(r['조건3'])}")
        st.caption(f"그날 등락률 **{p(r['등락률'])}** (기준 {p(sc.제자리_등락기준)} 이하)\n\n"
                   f"종가 위치: **{위치}** ({r['종가위치'] * 100:.0f}%)\n\n둘 중 하나만 맞으면 충족")


기간들 = {"1개월": 1, "3개월": 3, "6개월": 6, "1년": 12, "3년": 36, "10년": 120}   # 개월 수
봉들 = ["일봉", "주봉", "월봉"]
이평선 = [(5, "#2e7d32"), (20, "#f57c00"), (60, "#8e24aa"), (120, "#6d4c41")]   # 이동평균선(봉 개수, 색)


def 고르기(라벨, 옵션, 기본, key):
    """버튼 모양 선택 (옛 Streamlit 은 가로 라디오 버튼)"""
    if hasattr(st, "segmented_control"):
        v = st.segmented_control(라벨, 옵션, default=기본, key=key, label_visibility="collapsed")
        return v or 기본
    return st.radio(라벨, 옵션, index=옵션.index(기본), key=key, horizontal=True,
                    label_visibility="collapsed")


def 봉_만들기(df, 봉):
    """일봉 → 주봉/월봉 (각 봉의 날짜는 그 주·그 달의 마지막 거래일)"""
    if 봉 == "일봉":
        return df
    t = df.assign(_날짜=df.index)
    규칙들 = ["W-FRI"] if 봉 == "주봉" else ["ME", "M"]   # 옛 pandas 는 "M"
    for 규칙 in 규칙들:
        try:
            g = t.resample(규칙).agg({"Open": "first", "High": "max", "Low": "min",
                                      "Close": "last", "Volume": "sum", "_날짜": "last"})
            break
        except ValueError:
            continue
    g = g.dropna(subset=["Close"])
    return g.set_index("_날짜").rename_axis(None)


def 차트(이름, df, 신호날, 매수=False, 코드=None):
    키 = f"{코드 or 이름}_{'buy' if 매수 else 'sell'}"
    기간 = 고르기("기간", list(기간들), "6개월", f"기간_{키}")
    봉 = 고르기("봉", 봉들, "일봉", f"봉_{키}")

    시작 = df.index[-1] - pd.DateOffset(months=기간들[기간])
    원본 = df
    if 시작 < df.index[0] and 코드:          # 판단용 데이터(약 1년 4개월)보다 길면 따로 불러옴
        try:
            원본 = 긴주가(코드)
        except Exception as ex:
            st.caption(f"⚠️ 긴 기간 주가를 불러오지 못해 있는 만큼만 보여줍니다 ({ex})")
    봉데이터 = 봉_만들기(원본, 봉)
    if 봉 == "일봉" and (봉데이터.index >= 시작).sum() > 1000:
        봉 = "주봉"
        봉데이터 = 봉_만들기(원본, 봉)
        st.caption("기간이 길어 일봉 대신 주봉으로 보여줍니다.")
    보임 = 봉데이터.index >= 시작
    if not 보임.any():
        보임[-1:] = True
    d = 봉데이터[보임]
    if len(원본) and 원본.index[0] > 시작 + pd.Timedelta(days=20):
        st.caption(f"상장(또는 데이터 시작)이 {원본.index[0]:%Y-%m-%d} 이라 그 이후만 표시됩니다.")

    # 기간 요약 (보통 주식 앱처럼 기간 수익률·최고·최저)
    처음, 끝 = d["Open"].iloc[0], d["Close"].iloc[-1]
    수익 = 끝 / 처음 - 1
    색 = "#d32f2f" if 수익 > 0 else ("#1565c0" if 수익 < 0 else "#666")
    st.markdown(
        f"<div style='font-size:14px;color:#666;margin:2px 0 -6px 0'>{기간} 동안 "
        f"<b style='color:{색}'>{수익 * 100:+.2f}%</b> · 최고 <b>{d['High'].max():,.0f}</b> · "
        f"최저 <b>{d['Low'].min():,.0f}</b></div>", unsafe_allow_html=True)

    x = [f"{t:%Y-%m-%d}" for t in d.index]         # 날짜를 글자로 → 휴일·주말 빈칸 없이 붙여 그림
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28],
                        vertical_spacing=0.04)
    fig.add_trace(go.Candlestick(x=x, open=d["Open"], high=d["High"], low=d["Low"],
                                 close=d["Close"], name="주가", showlegend=False,
                                 increasing_line_color="#d32f2f", increasing_fillcolor="#d32f2f",
                                 decreasing_line_color="#1565c0", decreasing_fillcolor="#1565c0"),
                  row=1, col=1)
    단위 = {"일봉": "일", "주봉": "주", "월봉": "개월"}[봉]
    for n, c in 이평선:
        ma = 봉데이터["Close"].rolling(n).mean()[보임]
        if ma.notna().any():
            fig.add_trace(go.Scatter(x=x, y=ma, name=f"{n}{단위}", mode="lines",
                                     line=dict(color=c, width=1.2), hoverinfo="skip"),
                          row=1, col=1)

    상승 = (d["Close"] >= d["Open"]).to_numpy()
    vol색 = ["rgba(211,47,47,.35)" if u else "rgba(21,101,192,.35)" for u in 상승]
    강조 = "#1565c0" if 매수 else "#d32f2f"
    if 신호날:
        _, r = 신호날
        위치 = d.index.searchsorted(r["날짜"])      # 신호일이 들어 있는 봉
        if 위치 < len(d) and r["날짜"] >= d.index[0]:
            vol색[위치] = 강조
            fig.add_trace(go.Scatter(x=[x[위치]], y=[r["저가"] * 0.97 if 매수 else r["고가"] * 1.02],
                                     mode="markers+text", showlegend=False,
                                     marker=dict(symbol="triangle-up" if 매수 else "triangle-down",
                                                 size=14, color=강조),
                                     text=["매수 신호" if 매수 else "매도 신호"],
                                     textposition="bottom center" if 매수 else "top center", name="신호"),
                          row=1, col=1)
        if d["Low"].min() * 0.8 <= r["저가"] <= d["High"].max() * 1.2:
            fig.add_hline(y=r["저가"], line=dict(color=강조, width=1, dash="dot"),
                          annotation_text=f"신호일 저가 {r['저가']:,.0f}",
                          annotation_position="top left", row=1, col=1)
    fig.add_trace(go.Bar(x=x, y=d["Volume"], marker_color=vol색, name="거래량", showlegend=False),
                  row=2, col=1)

    # 아래 날짜 눈금: 6개 정도만, 기간에 맞는 모양으로
    짧음 = 봉 == "일봉" and 기간들[기간] <= 12
    n = len(d)
    위치들 = sorted({round(i * (n - 1) / 5) for i in range(6)}) if n > 1 else [0]
    fig.update_xaxes(type="category", tickmode="array", tickvals=[x[i] for i in 위치들],
                     ticktext=[f"{d.index[i]:%m/%d}" if 짧음 else f"{d.index[i]:%y.%m}" for i in 위치들],
                     tickangle=0)
    fig.update_layout(height=480, margin=dict(l=10, r=10, t=60, b=10),
                      xaxis_rangeslider_visible=False, showlegend=True,
                      legend=dict(orientation="h", x=0, y=1.0, yanchor="bottom", font=dict(size=11),
                                  bgcolor="rgba(0,0,0,0)"),
                      title=dict(text=f"{이름} · {기간} {봉}", y=0.98, yanchor="top"),
                      bargap=0.15)
    그래프(fig)
    크게보기_버튼(fig, f"{이름} · {기간} {봉} · {'매수' if 매수 else '매도'} 판단")


# ─────────────────────────────────────────────
# 그래프 크게 보기 (화면 가운데 모달창)
#  - 폰을 가로로 돌리면 가로 화면에 맞춰 다시 그림
#  - 화면 회전 잠금일 때는 [⟳ 가로로] 버튼으로 90° 돌려서 표시
#  - 두 손가락 벌리기/오므리기 = 확대/축소, 한 손가락 끌기 = 이동,
#    두 번 톡톡 = 확대/원래대로, PC는 마우스 휠로 확대
# ─────────────────────────────────────────────
_모달_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;padding:0;background:transparent;}
button{width:100%;height:44px;font-size:16px;font-weight:600;border-radius:8px;cursor:pointer;
  border:1px solid rgba(128,128,128,.45);background:#fff;color:#333;
  font-family:"Source Sans Pro",-apple-system,"Malgun Gothic",sans-serif;}
button:active{background:#f0f0f0;}
</style></head><body>
<button id="b">🔍 그래프 크게 보기 (확대·회전)</button>
<script>
const FIG = __FIG__;
const TITLE = __TITLE__;
function modalMain() {
  const W = window, doc = document;
  if (W.__openChartModal) return;
  const PLOTLY_URL = __PLOTLY_URL__;
  let plotlyP = null;
  const loadPlotly = () => plotlyP || (plotlyP = new Promise((res, rej) => {
    if (W.Plotly) return res(W.Plotly);
    const s = doc.createElement('script');
    s.src = PLOTLY_URL; s.onload = () => res(W.Plotly);
    s.onerror = () => { plotlyP = null; rej(new Error('그래프 도구를 불러오지 못했습니다')); };
    doc.head.appendChild(s);
  }));
  const el = (tag, css, text) => { const e = doc.createElement(tag); if (css) e.style.cssText = css; if (text) e.textContent = text; return e; };
  const btnCss = 'border:1px solid #ccc;background:#fff;color:#333;border-radius:8px;padding:6px 12px;'
    + 'font-size:15px;font-weight:600;cursor:pointer;white-space:nowrap;';

  W.__openChartModal = (figJson, title) => {
    const fig = JSON.parse(figJson);
    const ov = el('div', 'position:fixed;inset:0;z-index:1000000;background:rgba(0,0,0,.65);'
      + 'display:flex;align-items:center;justify-content:center;touch-action:none;');
    const box = el('div', 'background:#fff;color:#222;border-radius:12px;width:96vw;height:92vh;height:92dvh;'
      + 'display:flex;flex-direction:column;overflow:hidden;box-shadow:0 10px 40px rgba(0,0,0,.4);');
    const head = el('div', 'display:flex;align-items:center;gap:6px;padding:8px 10px;border-bottom:1px solid #eee;flex:0 0 auto;');
    const ttl = el('div', 'flex:1;min-width:0;font-weight:700;font-size:16px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;', title);
    const bRot = el('button', btnCss, '⟳ 가로로');
    const bReset = el('button', btnCss, '원래 크기');
    const bClose = el('button', btnCss + 'font-size:18px;padding:4px 12px;', '✕');
    bClose.setAttribute('aria-label', '닫기');
    head.append(ttl, bRot, bReset, bClose);
    const stage = el('div', 'flex:1;position:relative;overflow:hidden;touch-action:none;user-select:none;-webkit-user-select:none;');
    const rot = el('div', 'position:absolute;left:50%;top:50%;transform-origin:50% 50%;');
    const zoom = el('div', 'position:absolute;left:0;top:0;transform-origin:0 0;');
    const plot = el('div', '');
    const hint = el('div', 'position:absolute;left:50%;bottom:10px;transform:translateX(-50%);background:rgba(0,0,0,.6);'
      + 'color:#fff;font-size:13px;padding:5px 12px;border-radius:14px;pointer-events:none;white-space:nowrap;transition:opacity .6s;',
      '두 손가락으로 확대·축소, 끌어서 이동');
    const msg = el('div', 'position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#888;font-size:15px;', '그래프 불러오는 중...');
    zoom.append(plot); rot.append(zoom); stage.append(rot, msg, hint); box.append(head, stage); ov.append(box);
    doc.body.append(ov);
    setTimeout(() => { hint.style.opacity = '0'; }, 2500);

    let rotated = false, rw = 0, rh = 0, s = 1, tx = 0, ty = 0, ready = false;
    const apply = () => { zoom.style.transform = `translate(${tx}px,${ty}px) scale(${s})`; };
    const clamp = () => {
      s = Math.min(Math.max(s, 1), 8);
      tx = Math.min(0, Math.max(rw - rw * s, tx));
      ty = Math.min(0, Math.max(rh - rh * s, ty));
    };
    const resetZoom = () => { s = 1; tx = 0; ty = 0; apply(); };
    const layout = () => {
      const r = stage.getBoundingClientRect();
      if (W.innerWidth > W.innerHeight) rotated = false;   // 이미 가로 화면이면 돌릴 필요 없음
      bRot.textContent = rotated ? '⟲ 세로로' : '⟳ 가로로';
      bRot.style.display = W.innerWidth > W.innerHeight ? 'none' : '';
      rw = Math.round(rotated ? r.height : r.width);
      rh = Math.round(rotated ? r.width : r.height);
      rot.style.width = rw + 'px'; rot.style.height = rh + 'px';
      rot.style.transform = `translate(-50%,-50%) rotate(${rotated ? 90 : 0}deg)`;
      zoom.style.width = rw + 'px'; zoom.style.height = rh + 'px';
      plot.style.width = rw + 'px'; plot.style.height = rh + 'px';
      resetZoom();
      if (ready) W.Plotly.relayout(plot, {width: rw, height: rh});
    };
    layout();

    loadPlotly().then(P => {
      const lay = Object.assign({}, fig.layout || {}, {width: rw, height: rh, autosize: false});
      return P.newPlot(plot, fig.data, lay, {staticPlot: true, displayModeBar: false, responsive: false});
    }).then(() => { ready = true; msg.remove(); layout(); })
      .catch(e => { msg.textContent = (e && e.message) || '그래프를 그리지 못했습니다'; });

    // 화면 좌표 → 회전된 그래프 안의 좌표
    const toLocal = (x, y) => {
      const r = stage.getBoundingClientRect();
      const sx = x - (r.left + r.width / 2), sy = y - (r.top + r.height / 2);
      const [lx, ly] = rotated ? [sy, -sx] : [sx, sy];
      return {x: lx + rw / 2, y: ly + rh / 2};
    };
    const zoomAt = (p, ns) => {           // p 지점을 고정한 채 배율 변경
      const cx = (p.x - tx) / s, cy = (p.y - ty) / s;
      s = Math.min(Math.max(ns, 1), 8); tx = p.x - s * cx; ty = p.y - s * cy; clamp(); apply();
    };

    const pts = new Map();
    let g = null, lastTap = 0, lastTapPos = null, moved = false;
    const startGesture = () => {
      const arr = [...pts.values()].map(p => toLocal(p.x, p.y));
      if (arr.length >= 2) {
        const m = {x: (arr[0].x + arr[1].x) / 2, y: (arr[0].y + arr[1].y) / 2};
        g = {type: 'pinch', s0: s, tx0: tx, ty0: ty, m0: m,
             d0: Math.hypot(arr[0].x - arr[1].x, arr[0].y - arr[1].y) || 1};
      } else if (arr.length === 1) {
        g = {type: 'pan', tx0: tx, ty0: ty, p0: arr[0]};
      } else g = null;
    };
    stage.addEventListener('pointerdown', e => {
      stage.setPointerCapture && stage.setPointerCapture(e.pointerId);
      pts.set(e.pointerId, {x: e.clientX, y: e.clientY});
      if (pts.size === 1) moved = false;
      startGesture(); e.preventDefault();
    });
    stage.addEventListener('pointermove', e => {
      if (!pts.has(e.pointerId) || !g) return;
      pts.set(e.pointerId, {x: e.clientX, y: e.clientY});
      const arr = [...pts.values()].map(p => toLocal(p.x, p.y));
      if (g.type === 'pinch' && arr.length >= 2) {
        const m = {x: (arr[0].x + arr[1].x) / 2, y: (arr[0].y + arr[1].y) / 2};
        const d = Math.hypot(arr[0].x - arr[1].x, arr[0].y - arr[1].y);
        const ns = Math.min(Math.max(g.s0 * d / g.d0, 1), 8);
        const cx = (g.m0.x - g.tx0) / g.s0, cy = (g.m0.y - g.ty0) / g.s0;
        s = ns; tx = m.x - s * cx; ty = m.y - s * cy; moved = true;
      } else if (g.type === 'pan' && arr.length === 1) {
        const dx = arr[0].x - g.p0.x, dy = arr[0].y - g.p0.y;
        if (Math.abs(dx) + Math.abs(dy) > 6) moved = true;
        tx = g.tx0 + dx; ty = g.ty0 + dy;
      }
      clamp(); apply(); e.preventDefault();
    });
    const up = e => {
      if (!pts.has(e.pointerId)) return;
      const last = pts.get(e.pointerId);
      pts.delete(e.pointerId);
      if (pts.size === 0 && !moved && e.type === 'pointerup') {   // 두 번 톡톡 → 확대 / 원래대로
        const now = Date.now();
        if (now - lastTap < 320 && lastTapPos && Math.hypot(last.x - lastTapPos.x, last.y - lastTapPos.y) < 30) {
          if (s > 1.05) resetZoom(); else zoomAt(toLocal(last.x, last.y), 2.5);
          lastTap = 0;
        } else { lastTap = now; lastTapPos = last; }
      }
      startGesture();
    };
    stage.addEventListener('pointerup', up);
    stage.addEventListener('pointercancel', up);
    stage.addEventListener('wheel', e => {
      e.preventDefault();
      zoomAt(toLocal(e.clientX, e.clientY), s * Math.exp(-e.deltaY * 0.0015));
    }, {passive: false});
    // iOS 사파리의 화면 전체 확대(제스처) 막기 — 그래프만 확대되게
    const stopGesture = e => e.preventDefault();
    ['gesturestart', 'gesturechange', 'gestureend'].forEach(t => ov.addEventListener(t, stopGesture));

    const onResize = () => setTimeout(layout, 120);
    W.addEventListener('resize', onResize);
    W.addEventListener('orientationchange', onResize);
    const onKey = e => { if (e.key === 'Escape') close(); };
    doc.addEventListener('keydown', onKey);
    const close = () => {
      W.removeEventListener('resize', onResize);
      W.removeEventListener('orientationchange', onResize);
      doc.removeEventListener('keydown', onKey);
      try { if (ready) W.Plotly.purge(plot); } catch (e) {}
      ov.remove();
    };
    bClose.addEventListener('click', close);
    bReset.addEventListener('click', resetZoom);
    bRot.addEventListener('click', () => { rotated = !rotated; layout(); });
    ov.addEventListener('click', e => { if (e.target === ov) close(); });
  };
}
document.getElementById('b').addEventListener('click', () => {
  try {
    const P = window.parent;
    if (!P.__openChartModal) {
      const sc = P.document.createElement('script');
      sc.textContent = '(' + modalMain.toString() + ')();';
      P.document.head.appendChild(sc);
    }
    P.__openChartModal(JSON.stringify(FIG), TITLE);
  } catch (e) { document.getElementById('b').textContent = '크게 보기를 열 수 없습니다'; }
});
</script></body></html>"""


try:   # 설치된 plotly 와 같은 버전의 그래프 도구(plotly.js)를 모달창에서 사용
    from plotly.offline import get_plotlyjs_version as _pjv
    _PLOTLY_URL = f"https://cdn.plot.ly/plotly-{_pjv()}.min.js"
except Exception:
    _PLOTLY_URL = "https://cdn.plot.ly/plotly-2.35.2.min.js"


def 크게보기_버튼(fig, 제목):
    """그래프 아래에 [크게 보기] 버튼 — 누르면 화면 가운데 모달창으로 크게 표시"""
    그림 = fig.to_json().replace("</", "<\\/")
    components.html(_모달_HTML.replace("__FIG__", 그림).replace("__PLOTLY_URL__", json.dumps(_PLOTLY_URL))
                    .replace("__TITLE__", json.dumps(제목, ensure_ascii=False).replace("</", "<\\/")),
                    height=50)


# ─────────────────────────────────────────────
# 손가락 제스처 (주가 그래프·거래량 그래프 공통)
#  - 두 손가락 벌리기/오므리기 = 확대·축소 (날짜 방향)
#  - 한 손가락 옆으로 끌기 = 좌우 이동, 위아래로 끌기 = 평소처럼 화면 스크롤
#  - 짧게 누름 = 그날 수치, 두 번 톡톡 = 원래대로
#  - PC: 마우스 휠 = 확대·축소, 끌기 = 이동, 더블클릭 = 원래대로
#  브라우저가 손가락 움직임을 '스크롤'로 가져가 제스처가 끊기지 않도록
#  pointer 대신 touch 이벤트로 받고, 확대·옆 이동일 때만 스크롤을 막습니다.
# ─────────────────────────────────────────────
_손가락_JS = r"""
function 손가락(el, cb) {
  let m = null, x0 = 0, y0 = 0, px0 = 0, d0 = 1, last = 0;
  const rx = x => x - el.getBoundingClientRect().left;
  const stop = e => { e.preventDefault(); e.stopPropagation(); };
  el.addEventListener('touchstart', e => {
    const t = e.touches;
    if (t.length >= 2) {
      const a = rx(t[0].clientX), b = rx(t[1].clientX);
      d0 = Math.max(Math.abs(a - b), 8); px0 = (a + b) / 2; m = 'pinch'; cb.start(); stop(e);
    } else if (t.length === 1) { m = 'wait'; x0 = t[0].clientX; y0 = t[0].clientY; }
  }, {passive: false, capture: true});
  el.addEventListener('touchmove', e => {
    const t = e.touches;
    if (m === 'pinch') {
      if (t.length >= 2) {
        const a = rx(t[0].clientX), b = rx(t[1].clientX);
        cb.pinch(px0, d0 / Math.max(Math.abs(a - b), 8), (a + b) / 2);
      }
      stop(e); return;
    }
    if (m === 'done') { stop(e); return; }
    if (t.length !== 1) return;
    const dx = t[0].clientX - x0, dy = t[0].clientY - y0;
    if (m === 'wait') {
      if (Math.abs(dx) > 8 && Math.abs(dx) > Math.abs(dy)) { m = 'pan'; x0 = t[0].clientX; cb.start(); }
      else if (Math.abs(dy) > 8) m = 'scroll';
    }
    if (m === 'pan') { cb.pan(t[0].clientX - x0); stop(e); }
  }, {passive: false, capture: true});
  el.addEventListener('touchend', e => {
    if (e.touches.length === 0) {
      if (m === 'wait') {
        const now = Date.now();
        if (now - last < 320) { last = 0; cb.dbl(); stop(e); }
        else { last = now; if (cb.tap) cb.tap(rx(e.changedTouches[0].clientX)); }
      } else if (m === 'pan' || m === 'pinch' || m === 'done') stop(e);
      m = null;
    } else if (m === 'pinch') m = 'done';      // 두 손가락 중 하나만 뗀 경우: 남은 손가락은 무시
  }, {passive: false, capture: true});
  el.addEventListener('touchcancel', () => { m = null; }, {capture: true});
  // PC 마우스
  let md = null;
  el.addEventListener('pointerdown', e => {
    if (e.pointerType !== 'mouse' || e.button !== 0) return;
    md = {x: e.clientX, moved: false}; cb.start();
  });
  window.addEventListener('pointermove', e => {
    if (!md || e.pointerType !== 'mouse') return;
    const dx = e.clientX - md.x;
    if (Math.abs(dx) > 4) md.moved = true;
    if (md.moved) cb.pan(dx);
  });
  window.addEventListener('pointerup', e => {
    if (!md || e.pointerType !== 'mouse') return;
    const was = md; md = null;
    if (!was.moved && cb.tap) cb.tap(rx(e.clientX));
  });
  el.addEventListener('dblclick', e => { cb.dbl(); e.preventDefault(); });
  el.addEventListener('wheel', e => {
    e.preventDefault(); cb.wheel(rx(e.clientX), e.deltaY > 0 ? 1.2 : 1 / 1.2);
  }, {passive: false});
  ['gesturestart', 'gesturechange', 'gestureend'].forEach(t =>
    document.addEventListener(t, e => e.preventDefault()));   // iOS: 화면 전체 확대 막기
}
"""

_그래프_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;padding:0;background:transparent;overflow:hidden;
  font-family:"Source Sans Pro",-apple-system,"Malgun Gothic",sans-serif;}
#g{width:100%;height:__H__px;touch-action:pan-y;user-select:none;-webkit-user-select:none;}
#hint{position:absolute;left:50%;bottom:34px;transform:translateX(-50%);background:rgba(0,0,0,.55);
  color:#fff;font-size:12px;padding:4px 10px;border-radius:12px;pointer-events:none;white-space:nowrap;
  transition:opacity .8s;}
#msg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#888;font-size:14px;}
</style></head><body>
<div id="g"></div>
<div id="msg">그래프 불러오는 중...</div>
<div id="hint">두 손가락으로 확대·축소 · 옆으로 끌어 이동 · 두 번 톡톡 = 원래대로</div>
<script>__GESTURE__</script>
<script src="__PLOTLY_URL__"></script>
<script>
const FIG = __FIG__, Y = __Y__;
const gd = document.getElementById('g'), N = Y.x.length, MIN = Math.min(10, N);
let a = -0.5, b = N - 0.5, a0 = a, b0 = b, ready = false, raf = 0;
const clamp = () => {
  let s = Math.min(Math.max(b - a, MIN), N);
  a = Math.min(Math.max(a, -0.5), N - 0.5 - s); b = a + s;
};
const 범위 = () => {
  const i0 = Math.max(0, Math.ceil(a)), i1 = Math.min(N - 1, Math.floor(b));
  let lo = Infinity, hi = -Infinity, vm = 0;
  for (let i = i0; i <= i1; i++) {
    if (Y.lo[i] < lo) lo = Y.lo[i]; if (Y.hi[i] > hi) hi = Y.hi[i];
    if (Y.v.length && Y.v[i] > vm) vm = Y.v[i];
  }
  const pad = (hi - lo) * 0.16 || hi * 0.04;      // 위아래 신호 표시가 잘리지 않을 만큼 여백
  return {y: [lo - pad, hi + pad * 1.6], v: [0, vm * 1.12 || 1], i0, i1};
};
const 눈금 = (i0, i1) => {
  const n = i1 - i0, k = Math.min(5, n), vals = [], txt = [];
  const 길다 = (Date.parse(Y.x[i1]) - Date.parse(Y.x[i0])) / 864e5 > 330;
  for (let j = 0; j <= k; j++) {
    const i = Math.round(i0 + (n * j) / (k || 1));
    if (vals.includes(Y.x[i])) continue;
    vals.push(Y.x[i]);
    const s = Y.x[i];
    txt.push(길다 ? s.slice(2, 7).replace('-', '.') : s.slice(5, 10).replace('-', '/'));
  }
  return {vals, txt};
};
const 적용 = () => {
  if (!ready || raf) return;
  raf = requestAnimationFrame(() => {
    raf = 0;
    const r = 범위(), t = 눈금(r.i0, r.i1);
    const u = {'xaxis.range': [a, b], 'yaxis.range': r.y, 'xaxis.autorange': false, 'yaxis.autorange': false,
               'xaxis.tickvals': t.vals, 'xaxis.ticktext': t.txt};
    if (FIG.layout.xaxis2) Object.assign(u, {'xaxis2.range': [a, b], 'xaxis2.autorange': false,
               'xaxis2.tickvals': t.vals, 'xaxis2.ticktext': t.txt});
    if (FIG.layout.yaxis2 && Y.v.length) Object.assign(u, {'yaxis2.range': r.v, 'yaxis2.autorange': false});
    Plotly.relayout(gd, u);
  });
};
// 화면 x(px) → 그래프 안 위치(봉 번호)
const 위치 = px => {
  const xa = gd._fullLayout.xaxis, f = Math.min(1, Math.max(0, (px - xa._offset) / xa._length));
  return {f, len: xa._length};
};
try {
  const lay = Object.assign({}, FIG.layout, {autosize: true, dragmode: false});
  delete lay.width;
  Plotly.newPlot(gd, FIG.data, lay, {displayModeBar: false, scrollZoom: false, doubleClick: false,
                                     responsive: true, showTips: false}).then(() => {
    ready = true; document.getElementById('msg').remove(); 적용();
    setTimeout(() => { document.getElementById('hint').style.opacity = '0'; }, 3000);
  });
} catch (e) { document.getElementById('msg').textContent = '그래프를 그리지 못했습니다'; }
손가락(gd, {
  start: () => { a0 = a; b0 = b; },
  pinch: (px0, k, px) => {
    const p0 = 위치(px0), p = 위치(px), s0 = b0 - a0;
    const s = Math.min(Math.max(s0 * k, MIN), N), anchor = a0 + p0.f * s0;
    a = anchor - p.f * s; b = a + s; clamp(); 적용();
  },
  pan: dx => { const s = b0 - a0; a = a0 - dx / 위치(0).len * s; b = a + s; clamp(); 적용(); },
  dbl: () => { a = -0.5; b = N - 0.5; 적용(); },
  wheel: (px, k) => {
    const p = 위치(px), s0 = b - a, s = Math.min(Math.max(s0 * k, MIN), N), anchor = a + p.f * s0;
    a = anchor - p.f * s; b = a + s; clamp(); 적용();
  },
});
</script></body></html>"""


def 그래프(fig):
    """주가 그래프 표시 — 손가락 확대·축소가 되도록 직접 그림 (봉 그래프가 없으면 기본 방식)"""
    봉 = next((t for t in fig.data if t.type == "candlestick"), None)
    if 봉 is None:
        꽉차게(st.plotly_chart, fig)
        return
    막대 = next((t for t in fig.data if t.type == "bar"), None)
    Y = {"x": [str(v) for v in 봉.x],
         "lo": [float(v) for v in 봉.low], "hi": [float(v) for v in 봉.high],
         "v": [float(v) for v in 막대.y] if 막대 is not None else []}
    f = go.Figure(fig)
    f.update_layout(template="plotly_white",
                    font=dict(family='"Source Sans Pro", -apple-system, "Malgun Gothic", sans-serif'))
    높이 = int(f.layout.height or 480)
    html = (_그래프_HTML.replace("__GESTURE__", _손가락_JS)
            .replace("__PLOTLY_URL__", _PLOTLY_URL).replace("__H__", str(높이))
            .replace("__FIG__", f.to_json().replace("</", "<\\/"))
            .replace("__Y__", json.dumps(Y)))
    components.html(html, height=높이 + 4)


def 이후_표(결과, 매수=False):
    if 결과["이후"] is None:
        return
    r = 결과["기준일"]
    st.markdown("#### 신호 이후 흐름")
    이후 = 결과["이후"].head(sc.추가매수_기간 if 매수 else sc.확인_기간 + 2)
    if len(이후) == 0:
        st.caption("신호가 나온 날이 마지막 거래일이라 아직 이후 흐름이 없습니다.")
        return
    표 = pd.DataFrame({
        "날짜": [f"{x:%m/%d}" for x in 이후.index],
        "종가": [f"{x:,.0f}원" for x in 이후["Close"]],
        "상태": [("⬇ 신호일 저가 아래" + (" (2차 매수 구간)" if 매수 else "")) if c < r["저가"] else ("⬆ 신호일 고가 위" if c > r["고가"] else "-")
               for c in 이후["Close"]]})
    꽉차게(st.dataframe, 표, hide_index=True)


_거래량_HTML = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
html,body{margin:0;padding:0;background:transparent;overflow:hidden;
  font-family:"Source Sans Pro",-apple-system,"Malgun Gothic",sans-serif;color:#31333F;}
.row{display:flex;justify-content:space-between;align-items:center;font-size:12px;color:#888;gap:6px}
#ttl{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0}
#info{font-size:13px;line-height:1.4;min-height:2.8em;margin:3px 0 2px}
#wrap{position:relative;height:150px;border-bottom:1px solid #ccc;touch-action:pan-y;
  user-select:none;-webkit-user-select:none;cursor:crosshair}
canvas{position:absolute;inset:0;width:100%;height:100%}
.btn{border:1px solid #ccc;background:#fff;color:#333;border-radius:6px;font-size:14px;
  padding:0 9px;cursor:pointer;line-height:1.6;min-width:30px}
.btns{display:flex;gap:4px;flex:0 0 auto}
</style></head><body>
<div class="row"><span id="ttl"></span>
  <span class="btns"><button class="btn" id="zin" title="확대">＋</button><button class="btn" id="zout" title="축소">－</button><button class="btn" id="zreset" title="원래대로">↺</button></span></div>
<div id="info"></div>
<div id="wrap"><canvas id="cv"></canvas></div>
<div class="row"><span id="d0"></span><span id="mx"></span><span id="d1"></span></div>
<script>__GESTURE__</script>
<script>
const D = __DATA__, CHK = __CHK__, BASE = 60, MIN = 10;
const N = D.d.length, W = window;
const cv = document.getElementById('cv'), wrap = document.getElementById('wrap');
const $ = id => document.getElementById(id);
const fmt = v => Math.round(v).toLocaleString('ko-KR');
let cnt = Math.min(BASE, N), start = N - cnt, sel = -1;
const HINT = '<span style="color:#888">👆 막대를 누르면 그날 수치 · 두 손가락으로 확대·축소 · 끌어서 좌우 이동 · 두 번 누르면 원래대로</span>';

function fit() {                         // 내용 높이에 맞춰 iframe 높이 조절 (아래 날짜가 잘리지 않게)
  try { const h = Math.ceil(document.body.scrollHeight) + 2;
        if (W.frameElement && W.frameElement.style.height !== h + 'px') W.frameElement.style.height = h + 'px'; } catch (e) {}
}
function clampView() {
  cnt = Math.max(Math.min(MIN, N), Math.min(N, Math.round(cnt)));
  start = Math.max(0, Math.min(N - cnt, Math.round(start)));
}
function draw() {
  clampView();
  const dpr = W.devicePixelRatio || 1, w = wrap.clientWidth, h = wrap.clientHeight;
  if (cv.width !== Math.round(w * dpr)) { cv.width = Math.round(w * dpr); cv.height = Math.round(h * dpr); }
  const g = cv.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h);
  let mx = 1; for (let i = start; i < start + cnt; i++) mx = Math.max(mx, D.v[i]);
  const bw = w / cnt, top = h * 0.97;
  for (let i = start; i < start + cnt; i++) {
    const x = (i - start) * bw, bh = D.v[i] / mx * top;
    g.globalAlpha = (i === N - 1 || i === sel) ? 1 : 0.5;
    g.fillStyle = D.p[i] >= 0 ? '#e0262b' : '#1e5bd8';
    const gap = bw > 4 ? bw * 0.15 : 0;
    g.fillRect(x + gap, h - bh, Math.max(bw - gap * 2, 0.7), bh);
    if (i === sel) { g.globalAlpha = 1; g.strokeStyle = '#333'; g.lineWidth = 1.5;
      g.strokeRect(x + gap, h - bh, Math.max(bw - gap * 2, 0.7), bh); }
  }
  g.globalAlpha = 1; g.strokeStyle = '#888'; g.lineWidth = 1.3; g.setLineDash([4, 3]); g.beginPath();
  let on = false;
  for (let i = start; i < start + cnt; i++) {
    if (D.m[i] == null) continue;
    const x = (i - start + 0.5) * bw, y = h - D.m[i] / mx * top;
    on ? g.lineTo(x, y) : g.moveTo(x, y); on = true;
  }
  g.stroke(); g.setLineDash([]);
  $('ttl').innerHTML = `거래량 ${cnt}일 <span style="color:#e0262b">■</span>상승 `
    + `<span style="color:#1e5bd8">■</span>하락 ┄20일평균`;
  $('d0').textContent = D.d[start]; $('d1').textContent = D.d[start + cnt - 1];
  $('mx').textContent = '최대 ' + fmt(mx);
  if (sel >= 0) {
    const c = D.p[sel] >= 0 ? '#e0262b' : '#1e5bd8';
    const r = D.m[sel] ? ` · 20일평균의 ${(D.v[sel] / D.m[sel]).toFixed(1)}배` : '';
    $('info').innerHTML = `<b>${D.d[sel]}</b> · 거래량 <b>${fmt(D.v[sel])}</b>${r} · 종가 `
      + `<b style="color:${c}">${fmt(D.c[sel])} (${D.p[sel] >= 0 ? '+' : ''}${D.p[sel].toFixed(2)}%)</b>`;
  } else $('info').innerHTML = HINT;
  fit();
}
const zoomAt = (f, ncnt) => {            // 화면의 f(0~1) 위치를 고정한 채 보이는 봉 수 변경
  const anchor = start + f * cnt; cnt = ncnt; start = anchor - f * cnt; draw();
};
const reset = () => { cnt = Math.min(BASE, N); start = N - cnt; sel = -1; draw(); };
$('zin').onclick = () => zoomAt(1, cnt / 1.5);
$('zout').onclick = () => zoomAt(1, cnt * 1.5);
$('zreset').onclick = reset;

// 손가락·마우스 제스처 (공통 함수 '손가락': 두 손가락 = 확대·축소, 옆으로 끌기 = 이동,
// 위아래로 끌기 = 화면 스크롤, 짧게 누름 = 수치, 두 번 누름 = 원래대로)
let g0 = {s: start, c: cnt};
손가락(wrap, {
  start: () => { g0 = {s: start, c: cnt}; },
  pinch: (px0, k, px) => {
    const w = wrap.clientWidth, anchor = g0.s + px0 / w * g0.c;
    cnt = g0.c * k; clampView(); start = anchor - px / w * cnt; draw();
  },
  pan: dx => { start = g0.s - dx / (wrap.clientWidth / g0.c); draw(); },
  tap: px => {
    const i = start + Math.floor(px / (wrap.clientWidth / cnt));
    sel = (i === sel) ? -1 : Math.max(start, Math.min(start + cnt - 1, i)); draw();
  },
  dbl: reset,
  wheel: (px, k) => zoomAt(px / wrap.clientWidth, cnt * k),
});
W.addEventListener('resize', draw);

// 위쪽 '거래량' 칸(체크박스)을 누를 때만 이 그래프가 보이도록
function link() {
  let box = null, chk = null;
  try {
    box = W.frameElement && (W.frameElement.closest('[data-testid="stElementContainer"]')
      || W.frameElement.closest('.element-container') || W.frameElement.parentElement);
    chk = W.parent.document.getElementById(CHK);
  } catch (e) { draw(); return; }                        // 접근이 막히면 그냥 항상 보이게
  if (!chk) { setTimeout(link, 200); return; }
  const sync = () => { if (box) box.style.display = chk.checked ? '' : 'none'; if (chk.checked) draw(); };
  chk.addEventListener('change', sync); sync();
}
try { if (W.frameElement) { const b = W.frameElement.closest('[data-testid="stElementContainer"]'); if (b) b.style.display = 'none'; } } catch (e) {}
link(); draw();
</script></body></html>"""


def 거래량_그래프(df, 코드, 일수=250):
    """거래량 막대그래프 (위쪽 '거래량' 칸을 누르면 펼쳐짐).
    상승일 빨강·하락일 파랑, 점선은 20일 평균. 처음엔 최근 60거래일, 최대 1년(약 250거래일)까지.
    두 손가락으로 확대·축소, 한 손가락으로 좌우 이동, 막대를 누르면 그날 수치, 두 번 누르면 원래대로.
    PC에서는 마우스 휠로 확대·축소. (손가락 제스처는 스크립트가 필요해 components.html 안에서 그림)"""
    d = df.tail(일수 + 20)
    평균20 = d["Volume"].rolling(20).mean()
    등락 = (d["Close"] / d["Close"].shift(1) - 1) * 100
    d, 평균20, 등락 = d.tail(일수), 평균20.tail(일수), 등락.tail(일수)
    자료 = {
        "d": [f"{x:%Y-%m-%d}" for x in d.index],
        "v": [float(x) for x in d["Volume"]],
        "c": [float(x) for x in d["Close"]],
        "p": [round(float(x), 2) if pd.notna(x) else 0.0 for x in 등락],
        "m": [round(float(x)) if pd.notna(x) else None for x in 평균20],
    }
    html = (_거래량_HTML.replace("__GESTURE__", _손가락_JS)
            .replace("__DATA__", json.dumps(자료).replace("</", "<\\/"))
            .replace("__CHK__", json.dumps(f"vol-{코드}")))
    components.html(html, height=250)


def 시세값(df):
    """(현재가, 대비, 등락률%, 거래량, 색, 기호) — 영웅문처럼 상승 빨강▲, 하락 파랑▼, 보합 회색"""
    현재 = float(df["Close"].iloc[-1])
    전일 = float(df["Close"].iloc[-2]) if len(df) > 1 else 현재
    대비 = 현재 - 전일
    등락률 = 대비 / 전일 * 100 if 전일 else 0.0
    거래량 = float(df["Volume"].iloc[-1])
    return _시세튜플(현재, 대비, 등락률, 거래량)


def _시세튜플(현재, 대비, 등락률, 거래량):
    if 대비 > 0:
        색, 기호 = "#e0262b", "▲"
    elif 대비 < 0:
        색, 기호 = "#1e5bd8", "▼"
    else:
        색, 기호 = "#888", ""
    return 현재, 대비, 등락률, 거래량, 색, 기호


def 시세_머리(이름, 코드, df):
    """종목명 오른쪽에 현재가 · 대비(등락) · 거래량 (영웅문처럼 상승 빨강▲, 하락 파랑▼)
    거래량 칸을 누르면 아래에 거래량 그래프가 펼쳐짐 (다시 누르면 접힘)"""
    현재, 대비, 등락률, 거래량, 색, 기호 = 시세값(df)
    # 한 행 고정(모바일 포함): 화면 폭(vw)에 맞춰 글자 크기를 줄임 (긴 종목명만 칸 안에서 줄바꿈)
    #   1행: 종목명 | 현재가 | 등락(대비) | 거래량▾   (필드명 가운데 정렬)
    #   2행: (코드) |  금액  |   ▲대비    |  수량
    #   3행:        |        |  (+1.71%)  |
    # 거래량 칸은 <label>이라 누르면 숨은 체크박스가 바뀌고, 아래 거래량_그래프가 이를 보고 펼치거나 숨김
    라벨 = "font-size:clamp(10px,3vw,13px);color:#888;text-align:center;align-self:end"
    값 = "font-size:clamp(13px,4vw,22px);font-weight:700;text-align:center"
    작은값 = "font-size:clamp(11px,3.4vw,17px);font-weight:700;text-align:center"
    누름 = "cursor:pointer;-webkit-tap-highlight-color:transparent;user-select:none"
    id_ = f"vol-{코드}"
    st.markdown(f"""<div class="시세머리">
<style>
#{id_} {{ display:none; }}
#{id_}:checked ~ div .volarrow {{ display:inline-block; transform:rotate(180deg); }}
</style>
<input type="checkbox" id="{id_}">
<div style="display:grid;grid-template-columns:minmax(0,max-content) repeat(3,max-content);justify-content:start;
            column-gap:clamp(7px,2.6vw,32px);row-gap:1px;white-space:nowrap;
            line-height:1.25;margin:0.4em 0 0.2em">
  <div style="font-size:clamp(16px,5vw,30px);font-weight:800;white-space:normal;
              word-break:break-all;line-height:1.15;align-self:end">{이름}</div>
  <div style="{라벨}">현재가</div>
  <div style="{라벨}">등락(대비)</div>
  <label for="{id_}" style="{라벨};{누름}">거래량<span class="volarrow" style="display:inline-block">▾</span></label>
  <div style="font-size:clamp(11px,3.4vw,15px);color:#888">({코드})</div>
  <div style="{값};color:{색}">{현재:,.0f}</div>
  <div style="{값};color:{색}">{기호}{abs(대비):,.0f}</div>
  <label for="{id_}" style="{값};{누름};text-decoration:underline dotted #aaa;text-underline-offset:4px">{거래량:,.0f}</label>
  <div></div><div></div>
  <div style="{작은값};color:{색}">({등락률:+.2f}%)</div>
  <div></div>
</div>
</div>""", unsafe_allow_html=True)
    거래량_그래프(df, 코드)
    st.caption(f"기준: {df.index[-1]:%Y-%m-%d} 거래일 (장중에는 지연 시세, 최대 10분 캐시)")


def 한종목(코드, 이름):
    with st.spinner(f"{이름} 주가를 불러오는 중..."):
        try:
            df = 주가(코드)
        except Exception as ex:
            st.error(f"{이름}: 주가를 불러오지 못했습니다 ({ex}). 인터넷 연결을 확인하세요.")
            return
    시세_머리(이름, 코드, df)
    관심_버튼(코드, 이름)
    알림_버튼(코드, 이름)

    if len(df) <= sc.바닥_기간 + 1:
        st.warning("상장된 지 얼마 안 되어 데이터가 부족합니다 (약 6개월 이상 필요).")
        return
    매수탭, 매도탭, 와이코프탭 = st.tabs(["🔵 매수 판단", "🔴 매도 판단", "📐 와이코프"])
    with 매수탭:
        st.caption("룰: 주가가 한참 떨어진 바닥에서 거래량이 터지는데도 주가가 더 안 빠지면 매수")
        오늘, 신호날 = sc.판단_매수(df)
        시장 = None
        if 신호날:
            try:
                이름_ = 시장구분(코드)
                시장 = sc.시장_상황(지수(이름_), 신호날[1]["날짜"])
                if 시장:
                    시장["이름"] = "코스닥" if 이름_ == "KOSDAQ" else "코스피"
            except Exception:
                시장 = None   # 지수를 못 불러오면 시장 필터 없이 판정
        결과 = 판정하기_매수(df, 오늘, 신호날, 시장)
        판정_상자(결과)
        st.write("")
        조건_카드_매수(결과["기준일"])
        이후_표(결과, 매수=True)
        차트(이름, df, 신호날, 매수=True, 코드=코드)
    with 매도탭:
        st.caption("룰: 주가가 한참 오른 뒤 역대급 거래량이 터졌는데도 주가가 더 못 가고 제자리에서 멈추면 매도")
        오늘, 신호날 = sc.판단(df)
        결과 = 판정하기(df, 오늘, 신호날)
        판정_상자(결과)
        st.write("")
        조건_카드(결과["기준일"])
        이후_표(결과)
        차트(이름, df, 신호날, 코드=코드)
    with 와이코프탭:
        와이코프_탭(이름, 코드, df)
    st.divider()


# ─────────────────────────────────────────────
# 📐 와이코프 탭 (계산은 wyckoff.py) — 매집(바닥) / 분산(고점)
# ─────────────────────────────────────────────
_와이_색 = {"SC": "#ef6c00", "AR": "#757575", "ST": "#757575", "SPRING": "#2e7d32",
           "SOS": "#2e7d32", "LPS": "#2e7d32", "BREAK": "#c62828", "FAIL": "#c62828",
           "BC": "#ef6c00", "ARD": "#757575", "STD": "#757575", "UTAD": "#c62828",
           "SOW": "#c62828", "LPSY": "#c62828", "UP": "#2e7d32", "BACK": "#2e7d32"}
_와이_아래 = {"SC", "ST", "SPRING", "LPS", "BREAK", "ARD", "SOW"}      # 봉 아래에 표시할 신호
_와이_점 = {"SC": "🟠", "SPRING": "🟢", "SOS": "🟢", "LPS": "🟢", "BREAK": "🔴", "FAIL": "🔴",
           "BC": "🟠", "UTAD": "🔴", "SOW": "🔴", "LPSY": "🔴", "UP": "🟢", "BACK": "🟢"}
_와이_국면 = {
    "매집": {"A": "A · 하락 멈춤", "B": "B · 물량 모으기", "C": "C · 함정(스프링)",
           "D": "D · 힘 확인", "E": "E · 상승", "붕괴": "하단 붕괴", "실패": "돌파 실패",
           "없음": "매집 구간 없음"},
    "분산": {"A": "A · 상승 멈춤", "B": "B · 물량 넘기기", "C": "C · 함정(UTAD)",
           "D": "D · 약세 확인", "E": "E · 하락", "상승지속": "상단 돌파 (상승 지속)",
           "복귀": "하단 복귀", "없음": "분산 구간 없음"},
}
_와이_모드 = {"매집 (바닥)": "매집", "분산 (고점)": "분산"}


def 와이코프_차트(이름, 결과, 코드, 모드="매집"):
    d, 박스 = 결과["d"], 결과["박스"]
    처음 = max(0, 박스["시작"] - 40) if 박스 else max(0, len(d) - 120)
    처음 = min(처음, max(0, len(d) - 120))                 # 최소 120일은 보이게
    v = d.iloc[처음:]
    x = [f"{t:%Y-%m-%d}" for t in v.index]
    평균20 = d["Volume"].rolling(20).mean().iloc[처음:]

    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28],
                        vertical_spacing=0.04)
    fig.add_trace(go.Candlestick(x=x, open=v["Open"], high=v["High"], low=v["Low"],
                                 close=v["Close"], name="주가", showlegend=False,
                                 increasing_line_color="#d32f2f", increasing_fillcolor="#d32f2f",
                                 decreasing_line_color="#1565c0", decreasing_fillcolor="#1565c0"),
                  row=1, col=1)

    vol색 = ["rgba(150,150,150,.45)"] * len(v)
    if 박스:
        s, e = 박스["시작"] - 처음, min(박스["끝"], len(d) - 1) - 처음
        상, 하 = 박스["상단"], 박스["하단"]
        채움 = "rgba(46,125,50,.07)" if 모드 == "매집" else "rgba(198,40,40,.07)"
        fig.add_trace(go.Scatter(x=[x[s], x[e], x[e], x[s], x[s]], y=[하, 하, 상, 상, 하],
                                 fill="toself", fillcolor=채움, mode="lines",
                                 line=dict(width=0), hoverinfo="skip", showlegend=False),
                      row=1, col=1)
        끝남 = len(d) - 1 - 박스["끝"] > 40                    # 오래전에 끝난 박스는 점선을 조금만
        선끝 = min(len(v) - 1, e + 20) if 끝남 else len(v) - 1
        for y, 글 in ((상, "박스 상단"), (하, "박스 하단")):
            fig.add_trace(go.Scatter(x=[x[s], x[선끝]], y=[y, y], mode="lines",
                                     line=dict(color="#555", width=1, dash="dash"),
                                     name=f"{글} {y:,.0f}", hoverinfo="name", showlegend=False),
                          row=1, col=1)
        for ev in 결과["사건"]:
            i = ev["위치"] - 처음
            if i < 0:
                continue
            색 = _와이_색[ev["종류"]]
            아래 = ev["종류"] in _와이_아래
            y = v["Low"].iloc[i] * 0.975 if 아래 else v["High"].iloc[i] * 1.025
            fig.add_trace(go.Scatter(x=[x[i]], y=[y], mode="markers+text", showlegend=False,
                                     marker=dict(symbol="triangle-up" if 아래 else "triangle-down",
                                                 size=12, color=색),
                                     text=[ev["이름"]],
                                     textposition=("bottom" if 아래 else "top") + (
                                         " left" if i > len(v) * 0.8 else " right" if i < len(v) * 0.1 else " center"),
                                     textfont=dict(size=11, color=색),
                                     hovertext=f"{ev['이름']} · {ev['가격']:,.0f}<br>{ev['뜻']}",
                                     hoverinfo="text"),
                          row=1, col=1)
            vol색[i] = 색

    fig.add_trace(go.Bar(x=x, y=v["Volume"], marker_color=vol색, name="거래량", showlegend=False),
                  row=2, col=1)
    fig.add_trace(go.Scatter(x=x, y=평균20, mode="lines", line=dict(color="#888", width=1, dash="dot"),
                             name="20일 평균", hoverinfo="skip", showlegend=False),
                  row=2, col=1)
    n = len(v)
    위치들 = sorted({round(i * (n - 1) / 5) for i in range(6)}) if n > 1 else [0]
    fig.update_xaxes(type="category", tickmode="array", tickvals=[x[i] for i in 위치들],
                     ticktext=[f"{v.index[i]:%y.%m/%d}" for i in 위치들], tickangle=0)
    fig.update_layout(height=520, margin=dict(l=10, r=10, t=50, b=10),
                      xaxis_rangeslider_visible=False, showlegend=False,
                      title=dict(text=f"{이름} · 와이코프 {모드} 구간 (일봉)", y=0.98, yanchor="top"),
                      bargap=0.15)
    그래프(fig)
    크게보기_버튼(fig, f"{이름} · 와이코프 {모드} 구간")


def _와이_안내_상자(결과, 모드):
    if 모드 == "매집":
        제목, 설명, 단계 = wy.매수_안내(결과)
        머리 = "언제 사면 좋을까?"
        색표 = {"좋음": ("#2e7d32", "#e8f5e9", "🟢"), "공격": ("#ef6c00", "#fff3e0", "🟠"),
              "늦음": ("#ef6c00", "#fff3e0", "🟠"), "피함": ("#c62828", "#ffebee", "🔴")}
    else:
        제목, 설명, 단계 = wy.매도_안내(결과)
        머리 = "갖고 있다면 언제 팔까?"
        색표 = {"경고": ("#c62828", "#ffebee", "🔴"), "주의": ("#ef6c00", "#fff3e0", "🟠"),
              "안심": ("#2e7d32", "#e8f5e9", "🟢")}
    색, 배경, 아이콘 = 색표.get(단계, ("#555", "#f3f3f3", "⏳"))
    st.markdown(
        f"<div style='border:1px solid {색};background:{배경};padding:10px 14px;border-radius:6px;margin:8px 0 12px 0'>"
        f"<div style='font-size:13px;color:#666'>{머리}</div>"
        f"<div style='font-size:18px;font-weight:700;color:{색}'>{아이콘} {제목}</div>"
        f"<div style='font-size:15px;margin-top:4px'>{설명}</div></div>",
        unsafe_allow_html=True)


def _와이_판정_상자(결과, 모드, 마지막):
    국면, 오래됨 = 결과["국면"], 결과["오래됨"]
    if 모드 == "매집":
        좋음 = 국면 in ("C", "D", "E") and not 오래됨
        나쁨 = 국면 in ("붕괴", "실패") and not 오래됨
    else:
        좋음 = 국면 in ("상승지속", "복귀") and not 오래됨
        나쁨 = 국면 in ("C", "D", "E") and not 오래됨
    색, 배경 = ("#2e7d32", "#e8f5e9") if 좋음 else (("#c62828", "#ffebee") if 나쁨 else ("#555", "#f3f3f3"))
    st.markdown(
        f"<div style='border-left:5px solid {색};background:{배경};padding:10px 14px;border-radius:0 6px 6px 0'>"
        f"<div style='font-size:13px;color:#666'>{마지막:%Y-%m-%d} 종가 기준 · 지금 국면</div>"
        f"<div style='font-size:22px;font-weight:700;color:{색}'>{_와이_국면[모드].get(국면, 국면)}</div>"
        f"<div style='font-size:15px;margin-top:4px'>{결과['한줄']}</div></div>",
        unsafe_allow_html=True)


def _와이_예시(코드, 모드):
    if 모드 == "매집":
        st.caption("연습용 가상 주가예요. 투매 → 반등 → 재테스트 → 스프링 → 돌파 → 눌림 → 상승이 모두 나오는 모양입니다.")
        예시 = wy.분석(wy.예시_데이터())
        와이코프_차트("예시 종목", 예시, f"{코드}_ex", 모드)
        st.markdown(
            "- **초록 영역과 점선**: 매집 박스 (아래 = 박스 하단, 위 = 박스 상단)\n"
            "- **주황 ▲ SC**: 하락 끝 투매 · **회색 AR·ST**: 박스를 만드는 반등과 재테스트\n"
            "- **초록 ▲ 스프링 · ▼ SOS · ▲ LPS**: 매수 쪽 신호 (아래 거래량 막대도 같은 색)\n"
            "- 빨강 표시가 나오면 하단 붕괴나 돌파 실패예요")
    else:
        st.caption("연습용 가상 주가예요. 과열 → 급락 → 재시험 → 가짜 돌파 → 하단 붕괴 → 약한 반등 → 하락이 모두 나오는 모양입니다.")
        예시 = wy.분석_분산(wy.예시_데이터_분산())
        와이코프_차트("예시 종목", 예시, f"{코드}_ex", 모드)
        st.markdown(
            "- **빨간 영역과 점선**: 분산 박스 (위 = 박스 상단, 아래 = 박스 하단)\n"
            "- **주황 ▼ BC**: 상승 끝 과열 매수 · **회색 AR·ST**: 박스를 만드는 급락과 재시험\n"
            "- **빨강 ▼ UTAD · ▲ SOW · ▼ LPSY**: 매도 쪽 신호 (아래 거래량 막대도 같은 색)\n"
            "- 초록 표시가 나오면 상단 돌파(상승 지속)나 하단 복귀예요")


def _와이_진행줄(라벨, 단계들, 결과, 켜짐색):
    국면 = 결과["국면"]
    오래됨 = 결과["오래됨"]
    칸 = []
    for 글자, 이름 in 단계들:
        켜짐 = (국면 == 글자) and not 오래됨
        배경, 글색, 굵기 = (켜짐색, "#fff", "700") if 켜짐 else ("#eee", "#999", "400")
        칸.append(f"<div style='flex:1;background:{배경};color:{글색};font-weight:{굵기};text-align:center;"
                 f"padding:4px 2px;border-radius:4px;font-size:12px;line-height:1.25'>{글자}<br>{이름}</div>")
    if 국면 in (None, "없음"):
        꼬리 = "패턴 없음"
    elif 오래됨:
        꼬리 = "지난 패턴 (지금은 없음)"
    elif 국면 in ("붕괴", "실패", "상승지속", "복귀"):
        꼬리 = {"붕괴": "❗ 바닥 무너짐", "실패": "❗ 돌파 실패", "상승지속": "✅ 고점 경고 해제",
              "복귀": "✅ 하단 복귀"}[국면]
    else:
        꼬리 = ""
    꼬리 = f"<div style='font-size:12px;color:#666;margin-top:2px'>{꼬리}</div>" if 꼬리 else ""
    return (f"<div style='margin-top:8px'><div style='font-size:13px;color:#444;margin-bottom:3px'>{라벨}</div>"
            f"<div style='display:flex;gap:3px'>{''.join(칸)}</div>{꼬리}</div>")


def 와이코프_신호등(df):
    """매집·분산을 합친 '지금 할 일' — 와이코프 탭 맨 위"""
    매, 분 = wy.분석(df), wy.분석_분산(df)
    j = wy.종합(매, 분)
    색 = j["색"]
    줄들 = [(p, 표, 글, False) for p, 표, 글 in j["가격들"]] + [(j["지금"], "📍", "지금 가격", True)]
    줄들.sort(key=lambda t: -t[0])
    사다리 = []
    for p, 표, 글, 지금 in 줄들:
        if 지금:
            사다리.append(f"<div style='background:#fff8d6;border-radius:4px;padding:4px 6px;font-weight:700'>"
                        f"📍 지금 {p:,.0f}원</div>")
        else:
            차 = (p / j["지금"] - 1) * 100
            사다리.append(f"<div style='padding:4px 6px'>{표} <b>{p:,.0f}원</b> "
                        f"<span style='color:#888;font-size:12px'>({차:+.1f}%)</span><br>"
                        f"<span style='font-size:13px;color:#444'>{글}</span></div>")
    가격칸 = ""
    if j["가격들"]:
        가격칸 = ("<div style='margin-top:10px;border-top:1px solid #ddd;padding-top:8px'>"
                "<div style='font-size:13px;color:#666;margin-bottom:2px'>지켜볼 가격 (종가 기준)</div>"
                + "".join(사다리) + "</div>")
    # '기다리기 (뚜렷한 신호 없음)'은 좁은 화면에서도 한 줄로 — 화면 폭에 맞춰 글자 크기를 줄임
    제목글씨 = ("font-size:clamp(14px,5.2vw,26px);white-space:nowrap"
            if j["제목"] == "기다리기 (뚜렷한 신호 없음)" else "font-size:26px")
    st.markdown(
        f"<div style='border:2px solid {색};border-radius:10px;padding:12px 14px;margin:4px 0 6px 0'>"
        f"<div style='font-size:13px;color:#666'>와이코프로 본 지금 할 일 · {df.index[-1]:%Y-%m-%d} 종가 기준</div>"
        f"<div style='{제목글씨};font-weight:800;color:{색};margin:2px 0'>{j['아이콘']} {j['제목']}</div>"
        f"<div style='font-size:15px'>{j['설명']}</div>"
        f"{가격칸}"
        f"{_와이_진행줄('바닥 패턴 (매집) — 어디까지 왔나', wy.단계_매집, 매, '#2e7d32')}"
        f"{_와이_진행줄('고점 패턴 (분산) — 어디까지 왔나', wy.단계_분산, 분, '#c62828')}"
        f"<div style='font-size:12px;color:#888;margin-top:8px'>🟢 사기 · 🟡 기다리기 · 🔴 팔기/사지 않기 · ⚪ 신호 없음 · ✋ 손절선"
        f" — 공부용 참고이며 매수·매도 추천이 아닙니다.</div></div>",
        unsafe_allow_html=True)


def 와이코프_탭(이름, 코드, df):
    와이코프_신호등(df)
    st.markdown("<div style='font-size:14px;color:#666;margin:10px 0 2px 0'>자세히 보기</div>",
                unsafe_allow_html=True)
    선택 = 고르기("와이코프 종류", list(_와이_모드), "매집 (바닥)", f"wy_mode_{코드}")
    모드 = _와이_모드[선택]
    if 모드 == "매집":
        st.caption("매집: 하락 끝 박스권에서 큰손이 물량을 모으는 흔적 "
                   "(투매 → 반등 → 재테스트 → 스프링 → 돌파 → 눌림)을 찾아 그립니다.")
    else:
        st.caption("분산: 상승 끝 박스권에서 큰손이 물량을 넘기는 흔적 "
                   "(과열 매수 → 급락 → 재시험 → 가짜 돌파 → 하단 붕괴 → 약한 반등)을 찾아 그립니다.")
    if st.button("🔄 최신 시세로 다시 보기", key=f"wy_ref_{코드}"):
        주가.clear()
        (getattr(st, "rerun", None) or st.experimental_rerun)()

    결과 = wy.분석(df) if 모드 == "매집" else wy.분석_분산(df)
    국면 = 결과["국면"]
    if 국면 in (None, "없음"):
        st.info(결과["한줄"])
        _와이_안내_상자(결과, 모드)
        with st.expander(f"📘 {모드} 구간이 잡히면 이렇게 표시돼요 (예시)", expanded=True):
            _와이_예시(코드, 모드)
    else:
        _와이_판정_상자(결과, 모드, df.index[-1])
        _와이_안내_상자(결과, 모드)
        박스 = 결과["박스"]
        c1, c2, c3 = st.columns(3)
        c1.metric("박스 하단", f"{박스['하단']:,.0f}")
        c2.metric("박스 상단", f"{박스['상단']:,.0f}",
                  f"하단보다 {(박스['상단'] / 박스['하단'] - 1) * 100:.0f}% 위", delta_color="off")
        c3.metric("박스 기간", f"{박스['기간']}거래일")
        if 결과["거래량"] is not None:
            비 = 결과["거래량"]
            줄어듦 = "매집에 좋은 모양" if 모드 == "매집" else "사려는 힘이 약해지는 모양"
            st.caption((f"📉 박스 안 거래량이 갈수록 줄고 있어요 ({줄어듦})" if 비 < 0.85 else
                        "📈 박스 안 거래량이 갈수록 늘고 있어요" if 비 > 1.15 else
                        "➖ 박스 안 거래량은 비슷한 수준이에요") + f" · 뒤쪽/앞쪽 {비:.2f}배")

    와이코프_차트(이름, 결과, 코드, 모드)

    if 결과["사건"]:
        st.markdown("**찾은 신호**")
        줄 = [f"{_와이_점.get(ev['종류'], '⚪')} **{ev['날짜']:%Y-%m-%d} {ev['이름']}** "
             f"({ev['가격']:,.0f}) — {ev['뜻']}" for ev in 결과["사건"]]
        st.markdown("  \n".join(줄))

    if 모드 == "매집":
        with st.expander("💡 언제 사면 좋을까? (와이코프 매수 3자리)"):
            st.markdown(
                "와이코프에서는 **박스 안에서 사지 않고, 큰손이 물량을 다 모았다는 흔적이 보인 뒤에** 삽니다. "
                "대표적인 자리는 세 곳이에요.\n\n"
                "| 자리 | 성격 | 손절선 | 장단점 |\n|---|---|---|---|\n"
                "| ① 스프링 직후 | 공격적 | 스프링 저가 아래 | 가장 싸게 사지만, 진짜 붕괴일 수도 있어요 |\n"
                "| ② SOS 돌파일 | 중간 | 박스 상단 아래 | 확인 후 사지만, 이미 많이 오른 날이라 비쌀 수 있어요 |\n"
                "| ③ LPS 눌림 | 보수적 · **초보자 추천** | LPS 저가 또는 박스 상단 아래 | 돌파와 버팀을 모두 확인하고 사요. 눌림 없이 바로 오르면 놓칠 수 있어요 |\n\n"
                "**사지 않는 게 좋은 때**\n"
                "- 박스 한가운데 (위아래 어느 쪽으로 갈지 모름)\n"
                "- 박스 하단이 무너졌을 때 (스프링과 달리 며칠째 회복을 못 함)\n"
                "- 박스를 벗어나 이미 크게 오른 뒤 따라 사기\n\n"
                "**손절은 미리 정해 두세요.** 와이코프 신호도 자주 틀려요. "
                "산 이유(스프링·돌파·눌림)가 깨지는 가격, 즉 위 표의 손절선 아래로 내려가면 팔고 다시 기다리는 게 원칙이에요.")
        with st.expander("와이코프 매집 판정 기준 보기"):
            st.markdown(
                f"- **SC 투매**: {wy.하락_확인일}일 고점보다 {wy.하락_비율 * 100:.0f}% 이상 빠진 상태에서, "
                f"거래량이 20일 평균의 {wy.투매_거래량}배 이상 터진 바닥\n"
                f"- **AR 반등**: SC 뒤 30일 안의 최고가 (SC보다 {wy.반등_최소 * 100:.0f}~{wy.반등_최대 * 100:.0f}% 위) → 박스 상단\n"
                "- **ST 재테스트**: 하단 근처(+5% 안)로 다시 내려왔는데 거래량은 SC보다 적음\n"
                f"- **스프링**: 하단을 {wy.스프링_깊이 * 100:.0f}% 안쪽으로 깼다가 3일 안에 종가가 하단 위로 회복\n"
                f"- **SOS 돌파**: 종가가 상단을 넘고 거래량이 20일 평균의 {wy.돌파_거래량}배 이상\n"
                "- **LPS 눌림**: 돌파 후 25일 안의 첫 눌림이 상단 -5% 안에서 버팀\n"
                "- **하단 붕괴 / 돌파 실패**: 종가가 하단 95% 아래(또는 상단 97% 아래)로 3일 연속\n\n"
                "일봉 기준이라 장중에는 오늘 봉이 현재가로 계속 바뀝니다. 판정은 장 마감 뒤가 가장 정확해요. "
                "이 판정은 공부용 참고 자료이고 매수·매도 추천이 아닙니다.")
    else:
        with st.expander("💡 갖고 있다면 언제 팔까? (와이코프 매도 3자리)"):
            st.markdown(
                "분산 구간에서는 **박스 안에서 새로 사지 않고, 갖고 있다면 큰손이 물량을 다 넘긴 흔적이 보일 때** 팝니다.\n\n"
                "| 자리 | 성격 | 다시 볼 기준 | 장단점 |\n|---|---|---|---|\n"
                "| ① UTAD 직후 | 공격적 | 상단 위로 다시 며칠 버티면 진짜 돌파 | 가장 비싸게 팔지만, 진짜 돌파일 수도 있어요 (일부만 파는 방법도 있어요) |\n"
                "| ② SOW 하단 붕괴 | 중간 · **초보자 추천** | 하단 위로 다시 올라오면 복귀 | 약세를 확인하고 팔아요. 고점보다는 낮은 가격이에요 |\n"
                "| ③ LPSY 약한 반등 | 늦었을 때 | — | 붕괴 때 못 팔았다면 마지막 기회. 기다리다 E 국면에서 크게 잃는 경우가 많아요 |\n\n"
                "**주의할 점**\n"
                "- 분산처럼 보이던 박스가 실제로는 **재매집**(오르는 중간에 쉬어 가는 구간)일 때도 많아요. "
                "그래서 UTAD 하나만 보고 전부 팔기보다는 하단이 깨지는지까지 확인하는 게 일반적이에요.\n"
                "- 분산 박스 안에서 \"싸 보인다\"고 새로 사는 건 피하세요.")
        with st.expander("와이코프 분산 판정 기준 보기"):
            st.markdown(
                f"- **BC 과열 매수**: {wy.하락_확인일}일 저점보다 {wy.하락_비율 * 100:.0f}% 이상 오른 상태에서, "
                f"거래량이 20일 평균의 {wy.투매_거래량}배 이상 터진 고점\n"
                "- **AR 급락**: BC 뒤 30일 안의 최저가 → 박스 하단\n"
                "- **ST 재시험**: 상단 근처(-5% 안)로 다시 올라왔는데 거래량은 BC보다 적음\n"
                "- **UTAD 가짜 돌파**: 상단을 조금(약 8% 안쪽) 넘었다가 3일 안에 종가가 상단 아래로 복귀\n"
                f"- **SOW 하단 붕괴**: 종가가 하단 아래로 내려가고 거래량이 20일 평균의 {wy.돌파_거래량}배 이상\n"
                "- **LPSY 약한 반등**: 붕괴 후 25일 안의 첫 반등이 하단 +5% 안에서 막힘\n"
                "- **상단 돌파 / 하단 복귀**: 종가가 상단 위로(또는 하단 위로) 3일 연속 → 분산 신호가 약해짐\n\n"
                "매집 찾기와 같은 계산을 주가를 위아래로 뒤집어서 씁니다. "
                "이 판정은 공부용 참고 자료이고 매수·매도 추천이 아닙니다.")

# ─────────────────────────────────────────────
# 화면
# ─────────────────────────────────────────────
# 종목명 입력칸: 입력 글자를 굵고 크게 (안내 문구는 보통 굵기)
st.markdown("""<style>
div[data-testid="stTextInput"] input, .stTextInput input {
    font-size: 21px !important; font-weight: 700 !important; height: 2.4em; }
div[data-testid="stTextInput"] input::placeholder, .stTextInput input::placeholder {
    font-size: 17px; font-weight: 400; }
/* '판단하기' 버튼: 굵고 크게 */
div[data-testid="stFormSubmitButton"] button { min-height: 3em; }
div[data-testid="stFormSubmitButton"] button p {
    font-size: 22px !important; font-weight: 800 !important; }
/* 탭 이름(매수 판단·매도 판단·와이코프): 굵고 조금 크게 */
div[data-testid="stTabs"] [role="tab"] p,
div[data-testid="stTab"] p,
.stTabs button[data-baseweb="tab"] p {
    font-size: 17px !important; font-weight: 700 !important; }
/* 와이코프 '매집 (바닥) / 분산 (고점)' 선택 버튼: 굵고 조금 크게 (기간·봉 버튼은 그대로) */
[class*="st-key-wy_mode_"] p {
    font-size: 17px !important; font-weight: 700 !important; }
</style>""", unsafe_allow_html=True)

# 제목: 화면 폭에 맞춰 글자 크기가 줄어들어 모바일에서도 항상 한 줄
st.markdown(
    "<div style='font-size:clamp(20px, 7.5vw, 44px);font-weight:700;white-space:nowrap;"
    "line-height:1.25;margin:0 0 12px 0'>📊 매매 신호 판단기</div>",
    unsafe_allow_html=True)

# 로그인 (허용된 이메일만) — 로그인 전에는 여기서 멈춤
import auth
사용자 = auth.로그인_필요()
auth.로그아웃_버튼(사용자)
st.markdown("> **매수 룰:** 주가가 한참 떨어진 바닥에서 거래량이 터지는데도 주가가 더 안 빠지면 매수  \n"
            "> **매도 룰:** 주가가 한참 오른 뒤 역대급 거래량이 터졌는데도 주가가 더 못 가고 제자리에서 멈추면 매도")

now = pd.Timestamp.now(tz="Asia/Seoul")
if now.weekday() < 5 and 9 <= now.hour < 16:
    st.info("지금은 장중입니다. 오늘 거래량·종가가 아직 확정되지 않아 판정이 바뀔 수 있어요. "
            "정확한 판단은 장 마감(15:30) 이후에 하세요.")

# 관심종목 목록: 휴대폰에서도 칸이 아래로 쌓이지 않고 한 줄로 (이 상자 안에서만 적용)
st.markdown("""<style>
.st-key-watchlist_box div[data-testid="stHorizontalBlock"] {
    flex-wrap: nowrap !important; gap: 0.35rem !important; align-items: center; }
.st-key-watchlist_box div[data-testid="stColumn"], .st-key-watchlist_box div[data-testid="column"] {
    min-width: 0 !important; }
.st-key-watchlist_box div[data-testid="stVerticalBlock"] { gap: 0.1rem; }
.st-key-watchlist_box .wl-h { font-size: clamp(10px,3vw,13px); color: #888; text-align: center;
    border-bottom: 1px solid rgba(128,128,128,.3); padding-bottom: 2px; }
.st-key-watchlist_box .wl-v { font-size: clamp(12px,3.8vw,17px); font-weight: 700; text-align: center;
    white-space: nowrap; line-height: 1.2; }
.st-key-watchlist_box .wl-s { font-size: clamp(11px,3.5vw,15px); }
.st-key-watchlist_box .wl-code { font-size: clamp(10px,2.8vw,12px); color: #888; line-height: 1; }
.st-key-watchlist_box button { min-height: 0; padding: 0 2px; }
.st-key-watchlist_box div[data-testid="stColumn"]:first-child button { width: 100%; justify-content: flex-start; }
.st-key-watchlist_box div[data-testid="stColumn"]:first-child button div { justify-content: flex-start; }
/* 종목명 칸: 필드명·종목명·코드 모두 왼쪽 정렬 */
.st-key-watchlist_box div[data-testid="stColumn"]:first-child .wl-h { text-align: left; padding-left: 2px; }
.st-key-watchlist_box div[data-testid="stColumn"]:first-child div[data-testid="stButton"] { width: 100%; }
.st-key-watchlist_box div[data-testid="stColumn"]:first-child button div[data-testid="stMarkdownContainer"] {
    width: 100%; text-align: left; }
.st-key-watchlist_box div[data-testid="stColumn"]:first-child .wl-code { padding-left: 2px; }
.st-key-watchlist_box button p { font-size: clamp(13px,3.9vw,17px); font-weight: 700; text-align: left;
    white-space: normal; word-break: break-all; line-height: 1.15; }
.st-key-watchlist_box div[data-testid="stMarkdownContainer"] p { margin: 0; }
</style>""", unsafe_allow_html=True)
관심종목_화면()

with st.form("입력", clear_on_submit=True):   # 판단하기 누른 뒤에도 입력칸 비움
    입력 = st.text_input("종목명 (여러 개는 쉼표로 구분)", placeholder="예: 삼성전자, 에코프로비엠")
    눌림 = 꽉차게(st.form_submit_button, "판단하기", type="primary")

# 입력칸: 휴대폰 자동 대문자·자동 수정 끄기 (영문으로 쳐도 한글 변환이 정확하도록)
import streamlit.components.v1 as components
components.html("""<script>
try {
  const doc = window.parent.document;
  const fix = () => doc.querySelectorAll('input[type="text"], input:not([type])').forEach(e => {
    e.setAttribute('autocapitalize', 'off'); e.setAttribute('autocorrect', 'off');
    e.setAttribute('spellcheck', 'false'); e.setAttribute('lang', 'ko'); });
  fix(); new MutationObserver(fix).observe(doc.body, {childList: true, subtree: true});
} catch (e) {}
</script>""", height=0)

# 입력칸 자동완성: 입력한 글자로 시작하는 종목을 입력칸 아래에 펼쳐 보여줌
# (쉼표로 여러 개 입력할 때는 마지막 쉼표 뒤 글자로 찾음. ↑↓·Enter·클릭으로 선택, Esc로 닫기)
import json
try:
    _이름들 = {}
    for _c, _n in 종목목록():
        _이름들.setdefault(_n, _c)
    _자동완성 = sorted(([n, c] for n, c in _이름들.items()), key=lambda x: x[0])
except Exception:
    _자동완성 = []
_자동완성_json = json.dumps(_자동완성, ensure_ascii=False).replace("</", "<\\/")
components.html("""<script>
const NAMES = """ + _자동완성_json + """;
function main() {
  const doc = document, W = window;
  if (W.__stockAc) return;            // 한 번만 설치
  W.__stockAc = true;
  const box = doc.createElement('div');
  box.id = 'stock-ac';
  box.style.cssText = 'position:fixed;display:none;z-index:999999;max-height:320px;overflow-y:auto;'
    + 'border:1px solid rgba(128,128,128,.4);border-radius:8px;box-shadow:0 6px 18px rgba(0,0,0,.18);'
    + 'font-size:17px;-webkit-overflow-scrolling:touch;';
  doc.body.appendChild(box);
  const setVal = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
  const norm = s => s.replace(/\\s/g, '').toUpperCase();
  let inp = null, items = [], idx = -1, lastQ = null;
  // 마지막으로 누른 곳 (입력칸 포커스가 떠날 때 '판단하기'·자동완성 목록을 누른 것인지 구분)
  let lastDown = null, lastDownAt = 0;
  doc.addEventListener('pointerdown', e => { lastDown = e.target; lastDownAt = Date.now(); }, true);
  const 지우기 = el => {
    if (!el || !el.value) return;
    setVal.call(el, '');
    el.dispatchEvent(new Event('input', {bubbles: true}));
  };

  const split = v => { const i = v.lastIndexOf(','); return {head: i < 0 ? '' : v.slice(0, i + 1), tok: v.slice(i + 1)}; };
  const hide = () => { box.style.display = 'none'; items = []; idx = -1; lastQ = null; };
  const place = () => {
    if (!inp || box.style.display === 'none') return;
    const r = inp.getBoundingClientRect();
    box.style.left = r.left + 'px'; box.style.top = (r.bottom + 3) + 'px'; box.style.width = r.width + 'px';
  };
  const paint = () => {
    [...box.children].forEach((d, i) => {
      d.style.background = i === idx ? 'rgba(255,75,75,.15)' : 'transparent';
      if (i === idx) d.scrollIntoView({block: 'nearest'});
    });
  };
  const render = () => {
    if (!inp) return;
    const q = norm(split(inp.value).tok);
    if (!q) { hide(); return; }
    if (q === lastQ && box.style.display !== 'none') return;
    lastQ = q;
    const all = W.__stockNames || [];
    items = all.filter(([n, c]) => norm(n).startsWith(q) || c.startsWith(q)).slice(0, 50);
    if (!items.length || (items.length === 1 && norm(items[0][0]) === q)) { box.style.display = 'none'; return; }
    idx = -1; box.innerHTML = '';
    const cs = getComputedStyle(inp);
    box.style.background = cs.backgroundColor && cs.backgroundColor !== 'rgba(0, 0, 0, 0)' ? cs.backgroundColor : '#fff';
    box.style.color = cs.color;
    const qlen = split(inp.value).tok.trim().length;
    items.forEach(([n, c], i) => {
      const d = doc.createElement('div');
      d.style.cssText = 'padding:9px 14px;cursor:pointer;display:flex;justify-content:space-between;gap:10px;';
      const nm = doc.createElement('span');
      const b = doc.createElement('b'); b.textContent = n.slice(0, qlen);
      nm.appendChild(b); nm.appendChild(doc.createTextNode(n.slice(qlen)));
      const cd = doc.createElement('span'); cd.textContent = c; cd.style.cssText = 'opacity:.55;font-size:14px;';
      d.appendChild(nm); d.appendChild(cd);
      d.addEventListener('mouseenter', () => { idx = i; paint(); });
      d.addEventListener('mousedown', e => e.preventDefault());   // 입력칸 포커스 유지
      d.addEventListener('click', () => pick(i));
      box.appendChild(d);
    });
    box.style.display = 'block'; place(); paint();
  };
  const pick = i => {
    const it = items[i]; if (!it || !inp) return;
    const {head} = split(inp.value);
    setVal.call(inp, (head ? head + ' ' : '') + it[0]);
    inp.dispatchEvent(new Event('input', {bubbles: true}));
    inp.focus(); hide();
  };
  const bind = () => {
    const el = doc.querySelector('input[aria-label^="종목명"]');
    if (!el || el.__acBound) return;
    el.__acBound = true; inp = el;
    el.setAttribute('autocomplete', 'off');
    el.addEventListener('input', render);
    el.addEventListener('compositionupdate', () => setTimeout(render, 0));
    el.addEventListener('focus', () => { lastQ = null; render(); });
    // 포커스가 입력칸을 떠나면 입력 내용을 지움.
    // 단, '판단하기' 버튼이나 자동완성 목록을 눌러 떠난 경우는 지우지 않음 (검색은 해야 하므로)
    el.addEventListener('blur', () => {
      setTimeout(hide, 200);
      const t = Date.now() - lastDownAt < 1000 ? lastDown : null;
      const 제출 = t && t.closest && t.closest('[data-testid="stFormSubmitButton"], button[kind*="FormSubmit"]');
      const 목록 = t && box.contains(t);
      if (제출 || 목록) return;
      setTimeout(() => { if (doc.activeElement !== el) 지우기(el); }, 150);
    });
    el.addEventListener('keydown', e => {
      if (box.style.display === 'none' || !items.length) return;
      if (e.key === 'ArrowDown') { idx = Math.min(idx + 1, items.length - 1); paint(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { idx = Math.max(idx - 1, 0); paint(); e.preventDefault(); }
      else if (e.key === 'Enter' && idx >= 0) { e.preventDefault(); e.stopPropagation(); pick(idx); }
      else if (e.key === 'Escape') { hide(); }
      else if (e.key === 'Enter') { hide(); }
    }, true);
  };
  bind();
  new MutationObserver(bind).observe(doc.body, {childList: true, subtree: true});
  W.addEventListener('scroll', place, true);
  W.addEventListener('resize', place);
}
try {
  const P = window.parent;
  P.__stockNames = NAMES;
  if (!P.__stockAc) {
    const s = P.document.createElement('script');
    s.textContent = '(' + main.toString() + ')();';
    P.document.head.appendChild(s);
  }
} catch (e) {}
</script>""", height=0)

if 눌림 and 입력.strip():
    st.session_state["검색"] = [x.strip() for x in 입력.split(",") if x.strip()]
    st.session_state["관심_선택"] = None

for 항목 in st.session_state.get("검색", []):
    try:
        후보, 변환 = 후보찾기(항목)
    except Exception as ex:
        st.error(f"종목 목록을 불러오지 못했습니다 ({ex}). 인터넷 연결을 확인하세요.")
        break
    if not 후보:
        st.warning(f"'{항목}' 종목을 찾을 수 없습니다. 이름을 다시 확인하세요.")
        continue
    if 변환:
        st.caption(f"⌨️ 영문으로 입력되어 '{항목}' → **'{변환}'**(으)로 바꿔 찾았습니다.")
    if len(후보) > 1:
        선택 = st.selectbox(f"'{항목}'(으)로 찾은 종목이 여러 개입니다. 골라 주세요:",
                          ["선택하세요"] + [f"{n} ({c})" for c, n in 후보], key=f"sel_{항목}")
        if 선택 == "선택하세요":
            continue
        코드 = 선택.rsplit("(", 1)[1].rstrip(")")
        이름 = 선택.rsplit(" (", 1)[0]
    else:
        코드, 이름 = 후보[0]
    한종목(코드, 이름)

내_알림_종목()

with st.expander("판단 기준 자세히 보기"):
    st.markdown(f"""
**🔵 매수 룰**
- **① 한참 떨어졌나?** 최근 {sc.고점_기간}거래일(약 6개월) 최고가 대비 {sc.고점대비_하락기준*100:.0f}% 이하,
  또는 20일 평균가보다 {sc.이평선_하락이격기준*100:.0f}% 이하
- **② 거래량 폭발?** 평소(최근 {sc.평균거래량_기간}일 평균)의 {sc.매수_거래량_배수기준:.0f}배 이상이면서, 하락 시작 후 가장 큰 거래량
- **③ 더 안 빠졌나?** 그날 등락률 {sc.안빠짐_등락기준*100:.0f}% 이상, 또는 종가가 그날 가격 범위의 위쪽 절반(아래꼬리)
- 최근 {sc.신호_찾는_기간}거래일 안에 세 조건이 모두 맞은 날이 있으면 **매수 신호**
- 시장 필터 (그날 코스피/코스닥 지수 기준):
  - 지수가 {sc.시장필터_기간}일 평균선 **아래**이면서 6개월 고점 대비 {sc.시장급락_기준*100:.0f}% 이하(시장 급락) → **매수**
  - 지수가 {sc.시장필터_기간}일 평균선 아래지만 덜 빠졌으면(어정쩡한 약세) → **매수·주의**
  - 지수가 {sc.시장필터_기간}일 평균선 **위**(시장 강세) → **매수·주의** (개별 악재 가능성)
- **나눠 사기:** 신호가 나오면 절반만 사고, {sc.추가매수_기간}거래일 안에 종가가 신호일 저가 아래로 처음 내려오면 그날 나머지 절반 (**2차 매수 기회**로 표시·알림)

**🔴 매도 룰**
- **① 한참 올랐나?** 최근 {sc.바닥_기간}거래일 최저가 대비 +{sc.바닥대비_상승기준*100:.0f}% 이상,
  또는 20일 평균가보다 +{sc.이평선_이격기준*100:.0f}% 이상
- **② 역대급 거래량?** 평소의 {sc.거래량_배수기준:.0f}배 이상이면서, 상승 시작 후 가장 큰 거래량
- **③ 제자리에서 멈췄나?** 그날 상승률 +{sc.제자리_등락기준*100:.0f}% 이하, 또는 종가가 그날 가격 범위의 아래쪽 절반
- 세 조건이 모두 맞으면 **신호**
- 바닥 대비 +{sc.강한신호_상승기준*100:.0f}% 이상 올랐거나, ③의 두 기준(+1% 이하 **그리고** 아래쪽 절반)을 둘 다 만족하면 **강한 신호**, 아니면 **보통 강도**
- **강한 신호** 뒤 {sc.확인_기간}거래일 안에 종가가 신호일 저가를 깨면 **매도** 판정 → 절반 이상 매도
- **보통 강도** 신호는 저가를 깨도 매도 판정을 내지 않고 **관망**으로만 표시 (과거에 효과가 없었음)
- 신호 뒤 종가가 신호일 고가를 넘으면 **무효**
- 최근 액면분할 등으로 거래가 정지됐다가 거래량이 계단식으로 뛴 종목은 그 전후로 ② 거래량 비교를 하지 않음

기준 숫자는 `sell_check.py` 맨 위에서 바꿀 수 있습니다.
""")

with st.expander("이 룰들은 과거에 통했나? (백테스트 요약)"):
    st.markdown("""
2015년–2026년 코스피·코스닥 시가총액 상위 각 100종목으로 검증한 결과입니다.

**🔵 매수 룰** (2026년 11월 재검증, 신호 205건 — 60일 뒤 기준, '그냥 많이 떨어진 날'과 비교)
- 신호 전체: 60일 뒤 평균 **+16%** (중앙값 +9%), 오른 확률 **62%** / 그냥 많이 떨어진 날: 평균 +8%, 오른 확률 54%
- 하지만 성과는 **시장 상황에 따라 완전히 갈렸음** (그날 코스피/코스닥 지수 기준):

| 그날 시장 | 신호 수 | 60일 뒤 평균 | 중앙값 | 오른 확률 | 그냥 많이 떨어진 날 |
|---|---|---|---|---|---|
| **급락** (200일선 아래 + 6개월 고점 대비 -10% 이하) | 123 | **+24%** | **+19%** | **72%** | 오른 확률 62% |
| 어정쩡한 약세 (200일선 아래, 덜 빠짐) | 18 | +4% | -1% | 44% | 48% |
| 강세 (200일선 위) | 42 | -3% | -11% | 38% | 43% |

- → 이번에 **'어정쩡한 약세'도 매수·주의로 낮춤.** 상위 300종목으로 넓혀도 오른 확률 41% (76건)로 그냥 많이 떨어진 종목(47%)보다 못했음
- 시장 급락 때 신호의 꾸준함: 2015–2019년 65%, 2021–2026년 58%, 코스피 87%, 코스닥 63% (모두 오른 확률). 120일 뒤엔 오른 확률 82%
- **나눠 사기 효과:** 시장 급락 신호의 약 절반은 2주(9거래일) 안에 신호일 저가 아래로 내려왔는데, 이때 신호일에 샀다면 60일 뒤 오른 확률 69%(평균 +18%), **내려온 날 샀다면 81%(평균 +28%)**.
  절반은 신호일, 절반은 내려온 날 사는 방식이 2015–2019년(65%→71%), 2021–2026년(58%→59%), 코스닥(63%→67%)에서 한 번에 사는 것보다 나았고 코스피는 같았음(87%)
- 2주가 지난 뒤에야 처음 저가를 깬 경우는 그날 사도 오른 확률 51%로 의미 없음 → 신호 효력 끝
- 신호 직후 5일은 오른 확률 44%로 흔들림. 중간에 신호일 종가보다 **15% 이상 더 빠졌던 경우가 절반**, 28% 이상 빠졌던 경우가 4분의 1 → 한 번에 다 사면 버티기 어려움
- '고가 돌파 확인 후 매수', '저가 깨지면 손절', 거래량이 아주 큰 날(10배 이상) 빼기는 기간마다 방향이 달라 넣지 않음

⚠️ **매수 룰 결과를 볼 때 꼭 알아둘 점**
- 시장 급락 신호 123건 중 44건이 **2020년 코로나 폭락** 때 나왔습니다. 이 해를 빼면 60일 뒤 오른 확률 61%(평균 +15%)로 여전히 좋지만, 숫자가 꽤 내려갑니다.
- 검증 대상을 시가총액 상위 300종목으로 넓히면 시장 급락 때 신호도 오른 확률 64%(상위 100종목 72%)로 낮아지고, 2021년 이후만 보면 46%로 그냥 많이 떨어진 종목과 차이가 없었습니다. **덩치가 큰 종목일수록 잘 통했습니다.**
- 이 룰의 힘은 상당 부분 '시장 전체가 폭락했다가 회복하는 흐름'에서 나옵니다. 시장이 더 오래 빠지는 시기에는 함께 손해를 볼 수 있습니다.

**🔴 매도 룰** (2026년 11월 재검증, 신호 550건 — 60일 뒤 기준, '그냥 많이 오른 날'과 비교)
- 신호만으로는 효과가 없었음 (신호일에 팔았다면 60일 뒤 떨어진 확률 47% — 그냥 많이 오른 날과 같음)
- **강한 신호 + 2일 안에 저가 이탈** (115건) → 60일 뒤 **떨어진 확률 63%** (그냥 많이 오른 날 47%), 중앙값 **-6.0%** (많이 오른 날 +1.8%), 지수보다 못한 확률 63% (많이 오른 날 52%)
  - 앞 6년(2015–2020) 63% / 뒤 6년(2021–2026) 62%, 코스피 61% / 코스닥 63%로 꾸준함
  - **다음 날 바로** 깨진 경우가 가장 강함: 떨어진 확률 65%, 중앙값 -8.6%
  - 바닥 대비 +100% 이상 오른 뒤의 신호가 특히 강함: 떨어진 확률 65%, 중앙값 -8.8%
- 효과는 20–60일 단위. 120일 뒤엔 떨어진 확률 51%로 차이가 많이 줄어듦
- 평균 수익률은 +2%로 플러스 — 몇몇 종목이 이후 크게 올라 평균을 끌어올림. **'대부분은 빠지지만 가끔 크게 놓친다'**는 뜻

**바뀐 점** (이전 매도 룰과 비교)
- 확인 기간 3일 → **2일**: 강한 신호인데 3일째에야 깨진 경우는 떨어진 확률 50%로 효과 없음
- **보통 강도는 매도 판정 제외**: 저가를 깨도 60일 뒤 평균 +17%, 떨어진 확률 41%로 오히려 더 올랐음 (앞·뒤 기간, 코스피·코스닥 모두 같은 방향). 이전처럼 1/3 매도했다면 손해였음
- 그 결과 '매도' 판정 정확도: 떨어진 확률 51% → **63%**, 중앙값 -1.6% → **-6.0%** (대신 매도 판정 횟수는 226건 → 115건으로 줄어듦)
- 저가를 지킨 뒤 4–20일 사이에 늦게 깨진 경우: 60일 뒤 평균 +17%, 떨어진 확률 42% → 의미 없어서 '신호 끝'으로 안내
- 신호 뒤 고가 돌파(무효): 60일 뒤 평균 +35%, 떨어진 확률 33% → '무효' 판정이 맞았음
- 시장 지수 필터(매수 룰처럼)는 매도 룰에서는 건수가 적고 방향이 뚜렷하지 않아 넣지 않음
- 액면분할 직후 거래량이 '역대급'으로 잘못 잡히던 문제 수정 (예: 카카오 2021년 4월 분할 직후)

**📌 삼성전자 · SK하이닉스 · 삼성전기만 따로 보면** (2015년 1월–2026년 11월)
- **매수 신호: 세 종목 모두 0번.** 많이 떨어진 날은 많았지만(삼성전자 101일, SK하이닉스 139일, 삼성전기 171일), 거래량이 평소의 3배를 넘는 날이 거의 없었음
  - 2020년 3월 코로나 폭락 때도 거래량은 평소의 2.6–3.1배에 그쳐 신호가 나오지 않았음 (이후 60일 동안 삼성전자 +22%, SK하이닉스 +26%, 삼성전기 +53%)
  - 덩치가 아주 큰 종목은 거래량이 평소의 몇 배로 '폭발'하는 일이 드물어서, 이 매수 룰로는 거의 잡히지 않음
- **매도 신호: 4번, '매도' 판정은 0번**

| 종목 | 신호일 | 강도 | 앱 판정 | 60일 뒤 주가 |
|---|---|---|---|---|
| 삼성전기 | 2015-04-01 | 강한 신호 | 관망 (2일 동안 저가 지킴) | **-30%** (놓침) |
| 삼성전자 | 2021-01-11 | 보통 | 관망 | -7% |
| 삼성전기 | 2021-01-13 | 보통 | 관망 | -6% |
| 삼성전자 | 2026-03-04 | 강한 신호 | 관망 (2일 동안 저가 지킴) | **+103%** (안 판 게 맞았음) |

- SK하이닉스는 매수·매도 신호가 한 번도 없었음
- → 세 종목만 놓고 보면 신호가 너무 드물어 룰이 맞았는지 틀렸는지 말하기 어렵습니다. 이 종목들은 **"신호 없음" 판정이 '안전하다'는 뜻이 아니라 '룰이 잡지 못하는 종목'**에 가깝다고 보세요.
- **대형주 30종목으로 넓혀 봐도** (세 종목 포함, 지금 시가총액 상위 30):
  - 매수 신호 20건. 시장 급락 때 나온 13건은 60일 뒤 오른 확률 77%였지만, **그냥 시장 급락 때 많이 떨어진 대형주를 산 경우도 73%**여서 신호의 덕은 거의 없었음
  - '매도' 판정 6건. 60일 뒤 떨어진 확률 33%로, 그냥 많이 오른 날(39%)보다도 낮았음 → 대형주에서는 매도 룰도 효과가 보이지 않음
  - 거래량 기준을 3배에서 2배·1.5배로 낮춰도 신호가 거의 늘지 않음 (매수 20→27건). 신호를 막는 건 거래량 배수보다 '하락(상승) 시작 후 최대 거래량' 조건이었음
  - 그 조건까지 빼서 신호를 수십 건으로 늘려도 매수(급락장 78%)·매도(떨어진 확률 42~50%) 모두 그냥 산 날·그냥 오른 날과 비슷 → **대형주용 기준을 따로 두지 않음**
  - 결론: 시가총액 최상위 대형주에서는 두 룰 모두 '그냥 산 날·판 날'보다 나은 점이 보이지 않았습니다. 이런 종목은 룰보다 **'시장 전체가 급락했나'**가 훨씬 중요했습니다

⚠️ 지금 시가총액 상위 종목(=결국 살아남은 종목)만 검증해서, **특히 매수 룰 결과는 실제보다 좋게 나왔을 가능성**이 있습니다. 상장폐지되거나 계속 떨어진 종목은 빠져 있기 때문입니다.
반대로 **매도 룰은 실제보다 나쁘게 나왔을 가능성**이 있습니다 (살아남은 종목은 팔고 나서도 결국 오른 경우가 많기 때문).
""")
st.caption("이 결과는 정해진 룰에 따른 기계적 판정일 뿐, 투자 권유가 아닙니다.")
