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
        st.markdown("**📱 문자 알림** <span style='color:#888;font-size:13px'>"
                    "(신호가 뜬 날만 · 건당 약 18~45원)</span>", unsafe_allow_html=True)
        with st.form("문자설정"):
            번호 = st.text_input("휴대폰 번호", value=설정["전화"], placeholder="010-1234-5678")
            문자 = st.checkbox("메일과 함께 문자로도 받기", value=설정["문자"])
            저장 = st.form_submit_button("문자 설정 저장")
        if 저장:
            정리 = wl.번호_정리(번호)
            if 번호.strip() and not 정리:
                st.error("휴대폰 번호를 확인해 주세요 (예: 010-1234-5678).")
            elif 문자 and not 정리:
                st.error("문자로 받으려면 휴대폰 번호를 넣어 주세요.")
            else:
                def 고치기(s):
                    s["전화"], s["문자"] = 정리, bool(문자 and 정리)
                if 알림_바꾸기(사용자, 고치기):
                    st.rerun()
        if 설정["문자"] and 설정["전화"]:
            n = 설정["전화"]
            st.caption(f"📱 {n[:3]}-****-{n[-4:]} 로 문자도 보냅니다.")
        st.divider()
        if not 설정["종목"]:
            st.write("아직 등록한 종목이 없습니다.")
        for 코드, 이름 in sorted(설정["종목"].items(), key=lambda x: x[1]):
            a, b = st.columns([4, 1])
            a.markdown(f"**{이름}** <span style='color:#888'>({코드})</span>", unsafe_allow_html=True)
            if b.button("빼기", key=f"빼기_{코드}"):
                if 알림_바꾸기(사용자, lambda s, c=코드: s["종목"].pop(c, None)):
                    st.rerun()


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
    지난날 = len(df) - 1 - i
    이후 = df.iloc[i + 1:]
    확인구간 = 이후.head(sc.확인_기간)
    이탈 = 확인구간[확인구간["Close"] < r["저가"]]
    돌파 = bool((이후["Close"] > r["고가"]).any()) if len(이후) else False
    d = f"{r['날짜']:%m월 %d일}"

    강함 = r.get("강한신호", False)
    강도말 = ("**강한 신호**입니다 (바닥 대비 +100% 이상 올랐거나, 그날 오르지도 못하고 아래쪽에서 끝남). "
            "백테스트에서 하락 확률이 가장 높았던 유형입니다." if 강함 else
            "**보통 강도** 신호입니다. 백테스트에서 이 유형은 강한 신호보다 효과가 약했습니다.")
    if len(이탈):
        return dict(등급="매도", 제목="신호 발생 + 확인 완료" + (" · 강한 신호" if 강함 else " · 보통 강도"),
                    기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았고, {이탈.index[0]:%m월 %d일}에 그날 저가({원(r['저가'])})를 깼습니다.",
            강도말,
            "큰 거래량 싸움에서 파는 쪽이 이겼다는 뜻입니다. " +
            ("**룰대로라면 절반 이상 매도할 때입니다.**" if 강함 else
             "**룰대로라면 일부(1/3 정도) 매도**하고, 나머지는 흐름을 보며 판단하세요.")])
    if 돌파:
        return dict(등급="무효", 제목="신호 무효 — 오히려 고가를 넘어섰음", 기준일=r, 이후=이후, 설명=[
            f"{d}에 신호가 나왔지만, 이후 그날 고가({원(r['고가'])})를 넘어섰습니다.",
            "큰 거래량을 소화하고 다시 오르는 모습입니다. 신호는 일단 무시해도 됩니다."])
    if 지난날 < sc.확인_기간:
        남은 = sc.확인_기간 - 지난날
        return dict(등급="주의", 제목="신호 발생, 확인 중" + (" · 강한 신호" if 강함 else ""), 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았습니다. 원래 룰대로라면 바로 매도 대상입니다.",
            강도말,
            f"다만 백테스트에서는 {sc.확인_기간}일 안에 그날 저가를 깨는지 보고 판단하는 편이 결과가 더 좋았습니다.",
            f"👉 **앞으로 {남은}거래일 동안 종가가 {원(r['저가'])} 아래로 내려가면 매도.**"])
    return dict(등급="관망", 제목="신호는 나왔지만 저가를 지켰음", 기준일=r, 이후=이후, 설명=[
        f"{d}에 신호가 나왔지만 {sc.확인_기간}일 동안 저가를 지켰습니다.",
        f"급하게 팔 상황은 아니지만, 종가가 **{원(r['저가'])}** 아래로 내려가면 경계하세요."])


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
    이후 = df.iloc[i + 1:]
    현재 = df["Close"].iloc[-1]
    변화 = 현재 / r["종가"] - 1
    d = f"{r['날짜']:%m월 %d일}"
    이탈 = bool((이후["Close"] < r["저가"]).any()) if len(이후) else False

    if 시장 and 시장["강세"]:
        return dict(등급="매수·주의", 제목="시장은 멀쩡한데 이 종목만 폭락", 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았지만, 그날 {시장['이름']} 지수는 {sc.시장필터_기간}일 평균선 **위**(시장 강세)였습니다.",
            "시장 전체가 괜찮은데 이 종목만 크게 빠졌다면 **회사 자체의 악재**일 가능성이 큽니다.",
            "백테스트에서 이런 신호는 60일 뒤 평균 **-3%**, 떨어진 확률 **65%**로 오히려 손해였습니다.",
            "👉 **이 신호만 보고 사지 마세요.** 하락 이유(뉴스·공시)를 먼저 확인하세요."])
    시장말 = (f"그날 {시장['이름']} 지수도 {sc.시장필터_기간}일 평균선 아래(시장 전체 약세)였습니다. "
            "시장 전체가 겁먹고 던질 때 나온 신호로, 백테스트에서 성과가 가장 좋았던 유형입니다 "
            "(60일 뒤 평균 +21%, 오른 확률 70%)." if 시장 else None)
    if 이탈 and 현재 < r["저가"]:
        return dict(등급="매수·주의", 제목="신호는 나왔지만 그날 저가 아래로 내려옴", 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았지만, 지금 가격({원(현재)})이 그날 저가({원(r['저가'])})보다 낮습니다.",
            "백테스트에서는 이런 경우도 60일 뒤 평균 수익이 플러스였지만, 바닥이 한 번 더 깨진 것이라 흔들림이 큽니다.",
            "👉 산다면 **한 번에 다 사지 말고 나눠서**, 손절 기준을 먼저 정하세요."])
    설명 = [f"{d}에 세 조건이 모두 맞았습니다. 큰손이 쏟아지는 물량을 받아냈을 가능성이 있는 날입니다.",
          f"신호일 종가 {원(r['종가'])} → 현재 {원(현재)} ({sc.퍼센트(변화)})"]
    if 시장말:
        설명.append(시장말)
    if 변화 >= 0.15:
        설명.append("⚠️ 신호 이후 **이미 많이 올랐습니다.** 지금 따라 사면 신호일에 산 것과 결과가 다를 수 있어요.")
    설명.append("백테스트에서는 신호 직후 며칠은 오히려 흔들렸고(5일 평균 -0.3%), 20~60일 뒤에 성과가 났습니다. "
              f"👉 **나눠서 사고**, 종가가 그날 저가 **{원(r['저가'])}** 아래로 크게 내려가면 다시 판단하세요.")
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
        st.caption(f"6개월 최저가 대비 **{p(r['상승률'])}** (기준 +50%)\n\n"
                   f"20일 평균가 대비 **{p(r['이격률'])}** (기준 +20%)\n\n둘 중 하나만 넘으면 충족")
    with c2:
        st.markdown(f"**② 역대급 거래량?**\n\n### {표(r['조건2'])}")
        st.caption(f"평소의 **{r['거래량배수']:.1f}배** (기준 {sc.거래량_배수기준:.0f}배)\n\n"
                   f"상승 시작 후 최대: **{'예' if r['상승후최대'] else '아니오'}**\n\n둘 다 맞아야 충족")
    with c3:
        위치 = "고가 근처" if r["종가위치"] > 0.7 else ("저가 근처" if r["종가위치"] < 0.3 else "중간")
        st.markdown(f"**③ 제자리에서 멈췄나?**\n\n### {표(r['조건3'])}")
        st.caption(f"그날 등락률 **{p(r['등락률'])}** (기준 +1% 이하)\n\n"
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
    꽉차게(st.plotly_chart, fig, key=f"chart_{키}_{기간}_{봉}")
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


def 이후_표(결과):
    if 결과["이후"] is None:
        return
    r = 결과["기준일"]
    st.markdown("#### 신호 이후 흐름")
    이후 = 결과["이후"].head(sc.확인_기간 + 2)
    if len(이후) == 0:
        st.caption("신호가 나온 날이 마지막 거래일이라 아직 이후 흐름이 없습니다.")
        return
    표 = pd.DataFrame({
        "날짜": [f"{x:%m/%d}" for x in 이후.index],
        "종가": [f"{x:,.0f}원" for x in 이후["Close"]],
        "상태": ["⬇ 신호일 저가 아래" if c < r["저가"] else ("⬆ 신호일 고가 위" if c > r["고가"] else "-")
               for c in 이후["Close"]]})
    꽉차게(st.dataframe, 표, hide_index=True)


def 한종목(코드, 이름):
    with st.spinner(f"{이름} 주가를 불러오는 중..."):
        try:
            df = 주가(코드)
        except Exception as ex:
            st.error(f"{이름}: 주가를 불러오지 못했습니다 ({ex}). 인터넷 연결을 확인하세요.")
            return
    st.markdown(f"## {이름} <span style='font-size:16px;color:#888'>({코드})</span>",
                unsafe_allow_html=True)
    현재 = df["Close"].iloc[-1]
    등락 = 현재 / df["Close"].iloc[-2] - 1
    st.caption(f"마지막 거래일 {df.index[-1]:%Y-%m-%d} · 종가 {현재:,.0f}원 ({등락 * 100:+.2f}%)")
    알림_버튼(코드, 이름)

    if len(df) <= sc.바닥_기간 + 1:
        st.warning("상장된 지 얼마 안 되어 데이터가 부족합니다 (약 6개월 이상 필요).")
        return
    매수탭, 매도탭 = st.tabs(["🔵 매수 판단", "🔴 매도 판단"])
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
        이후_표(결과)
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
    st.divider()


# ─────────────────────────────────────────────
# 화면
# ─────────────────────────────────────────────
# 종목명 입력칸: 입력 글자를 굵고 크게 (안내 문구는 보통 굵기)
st.markdown("""<style>
div[data-testid="stTextInput"] input, .stTextInput input {
    font-size: 21px !important; font-weight: 700 !important; height: 2.4em; }
div[data-testid="stTextInput"] input::placeholder, .stTextInput input::placeholder {
    font-size: 17px; font-weight: 400; }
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

with st.form("입력"):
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
    el.addEventListener('blur', () => setTimeout(hide, 200));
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
- 단, 그날 시장 지수(코스피/코스닥)가 {sc.시장필터_기간}일 평균선 **위**였으면 **매수·주의** (개별 악재 가능성)

**🔴 매도 룰**
- **① 한참 올랐나?** 최근 {sc.바닥_기간}거래일 최저가 대비 +{sc.바닥대비_상승기준*100:.0f}% 이상,
  또는 20일 평균가보다 +{sc.이평선_이격기준*100:.0f}% 이상
- **② 역대급 거래량?** 평소의 {sc.거래량_배수기준:.0f}배 이상이면서, 상승 시작 후 가장 큰 거래량
- **③ 제자리에서 멈췄나?** 그날 상승률 +{sc.제자리_등락기준*100:.0f}% 이하, 또는 종가가 그날 가격 범위의 아래쪽 절반
- 세 조건이 모두 맞으면 **신호**. 그 뒤 {sc.확인_기간}거래일 안에 종가가 신호일 저가를 깨면 **매도** 판정
- 바닥 대비 +{sc.강한신호_상승기준*100:.0f}% 이상 올랐거나, ③의 두 기준(+1% 이하 **그리고** 아래쪽 절반)을 둘 다 만족하면 **강한 신호** → 절반 이상 매도, 아니면 1/3 정도

기준 숫자는 `sell_check.py` 맨 위에서 바꿀 수 있습니다.
""")

with st.expander("이 룰들은 과거에 통했나? (백테스트 요약)"):
    st.markdown("""
2015년~2026년 코스피·코스닥 시가총액 상위 각 100종목으로 검증한 결과입니다.

**🔵 매수 룰** (신호 159건)
- 신호 후 60일 평균 수익률 **+15.1%** (중앙값 +9.6%), 오른 확률 61%
- 비교: 그냥 많이 떨어진 날에 샀다면 평균 +7.7% (중앙값 +2.1%), 오른 확률 54%
- 다만 신호 직후 5일은 평균 -0.3%로 흔들림 → 나눠서 사는 게 유리

**🔴 매도 룰** (신호 464건)
- 신호만으로는 효과가 거의 없었음
- 신호 후 3일 안에 그날 저가를 깬 경우: 60일 수익률 평균 +2~5%, 하락 확률 55% 내외
- 저가를 지킨 경우: 평균 +18~24% → 그래서 '확인 후 매도' 방식 사용

**2026년 11월 재검증** (코스피·코스닥 시총 상위 각 100종목, 2015~2026, 앞 7년/뒤 5년 나눠서 확인)
- 매수: 시장 지수가 200일선 **아래**일 때 신호 → 60일 평균 +21%, 오른 확률 70% / **위**일 때 → 평균 -3%, 오른 확률 35%. 앞·뒤 기간 모두, 60·120·200일선 모두 같은 방향
- 매수: '고가 돌파 확인 후 매수'나 '저가 깨지면 손절'은 오히려 성과가 나빠져 넣지 않음
- 매도: 강한 신호 + 저가 이탈 → 60일 뒤 하락 확률 54% (그냥 많이 오른 날 45%), 중앙값 -2.6%. 보통 강도는 차이가 거의 없음

⚠️ 지금 시가총액 상위 종목(=결국 살아남은 종목)만 검증해서, **특히 매수 룰 결과는 실제보다 좋게 나왔을 가능성**이 있습니다. 상장폐지되거나 계속 떨어진 종목은 빠져 있기 때문입니다.
""")
st.caption("이 결과는 정해진 룰에 따른 기계적 판정일 뿐, 투자 권유가 아닙니다.")
