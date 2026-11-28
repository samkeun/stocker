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

import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # 같은 폴더의 sell_check.py 사용
import sell_check as sc

st.set_page_config(page_title="매도 신호 판단기", page_icon="📉", layout="centered")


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


def 후보찾기(입력):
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

    if len(이탈):
        return dict(등급="매도", 제목="신호 발생 + 확인 완료", 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았고, {이탈.index[0]:%m월 %d일}에 그날 저가({원(r['저가'])})를 깼습니다.",
            "큰 거래량 싸움에서 파는 쪽이 이겼다는 뜻입니다. **룰대로라면 절반 이상 매도할 때입니다.**"])
    if 돌파:
        return dict(등급="무효", 제목="신호 무효 — 오히려 고가를 넘어섰음", 기준일=r, 이후=이후, 설명=[
            f"{d}에 신호가 나왔지만, 이후 그날 고가({원(r['고가'])})를 넘어섰습니다.",
            "큰 거래량을 소화하고 다시 오르는 모습입니다. 신호는 일단 무시해도 됩니다."])
    if 지난날 < sc.확인_기간:
        남은 = sc.확인_기간 - 지난날
        return dict(등급="주의", 제목="신호 발생, 확인 중", 기준일=r, 이후=이후, 설명=[
            f"{d}에 세 조건이 모두 맞았습니다. 원래 룰대로라면 바로 매도 대상입니다.",
            f"다만 백테스트에서는 {sc.확인_기간}일 안에 그날 저가를 깨는지 보고 판단하는 편이 결과가 더 좋았습니다.",
            f"👉 **앞으로 {남은}거래일 동안 종가가 {원(r['저가'])} 아래로 내려가면 매도.**"])
    return dict(등급="관망", 제목="신호는 나왔지만 저가를 지켰음", 기준일=r, 이후=이후, 설명=[
        f"{d}에 신호가 나왔지만 {sc.확인_기간}일 동안 저가를 지켰습니다.",
        f"급하게 팔 상황은 아니지만, 종가가 **{원(r['저가'])}** 아래로 내려가면 경계하세요."])


색 = {"안전": ("#e8f5e9", "#2e7d32", "🟢"), "무효": ("#e8f5e9", "#2e7d32", "🟢"),
     "관망": ("#fff8e1", "#b26a00", "🟡"), "주의": ("#fff3e0", "#e65100", "🟠"),
     "매도": ("#ffebee", "#c62828", "🔴")}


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


def 차트(이름, df, 신호날):
    d = df.iloc[-120:]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.72, 0.28],
                        vertical_spacing=0.04)
    fig.add_trace(go.Candlestick(x=d.index, open=d["Open"], high=d["High"], low=d["Low"],
                                 close=d["Close"], name="주가",
                                 increasing_line_color="#d32f2f", decreasing_line_color="#1565c0"),
                  row=1, col=1)
    fig.add_trace(go.Scatter(x=d.index, y=df["Close"].rolling(20).mean().iloc[-120:],
                             name="20일 평균", line=dict(color="#888", width=1, dash="dash")),
                  row=1, col=1)
    vol색 = ["#bdbdbd"] * len(d)
    if 신호날:
        _, r = 신호날
        if r["날짜"] in d.index:
            vol색[d.index.get_loc(r["날짜"])] = "#d32f2f"
        fig.add_hline(y=r["저가"], line=dict(color="#d32f2f", width=1, dash="dot"),
                      annotation_text=f"신호일 저가 {r['저가']:,.0f}", row=1, col=1)
        fig.add_trace(go.Scatter(x=[r["날짜"]], y=[r["고가"] * 1.02], mode="markers+text",
                                 marker=dict(symbol="triangle-down", size=14, color="#d32f2f"),
                                 text=["신호"], textposition="top center", name="신호"),
                      row=1, col=1)
    fig.add_trace(go.Bar(x=d.index, y=d["Volume"], marker_color=vol색, name="거래량"),
                  row=2, col=1)
    fig.update_layout(height=480, margin=dict(l=10, r=10, t=30, b=10),
                      xaxis_rangeslider_visible=False, showlegend=False,
                      title=f"{이름} 최근 6개월")
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])
    꽉차게(st.plotly_chart, fig)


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

    오늘, 신호날 = sc.판단(df)
    if 오늘 is None:
        st.warning("상장된 지 얼마 안 되어 데이터가 부족합니다 (약 6개월 이상 필요).")
        return
    결과 = 판정하기(df, 오늘, 신호날)
    판정_상자(결과)
    st.write("")
    조건_카드(결과["기준일"])

    if 결과["이후"] is not None:
        r = 결과["기준일"]
        st.markdown("#### 신호 이후 흐름")
        이후 = 결과["이후"].head(sc.확인_기간 + 2)
        if len(이후) == 0:
            st.caption("신호가 나온 날이 마지막 거래일이라 아직 이후 흐름이 없습니다.")
        else:
            표 = pd.DataFrame({
                "날짜": [f"{x:%m/%d}" for x in 이후.index],
                "종가": [f"{x:,.0f}원" for x in 이후["Close"]],
                "상태": ["⬇ 저가 깨짐" if c < r["저가"] else ("⬆ 고가 돌파" if c > r["고가"] else "-")
                       for c in 이후["Close"]]})
            꽉차게(st.dataframe, 표, hide_index=True)
    차트(이름, df, 신호날)
    st.divider()


# ─────────────────────────────────────────────
# 화면
# ─────────────────────────────────────────────
st.title("📉 매도 신호 판단기")
st.markdown("> **룰:** 주가가 한참 오른 뒤 역대급 거래량이 터졌는데도 "
            "주가가 더 못 가고 제자리에서 멈추면 매도한다")

now = pd.Timestamp.now(tz="Asia/Seoul")
if now.weekday() < 5 and 9 <= now.hour < 16:
    st.info("지금은 장중입니다. 오늘 거래량·종가가 아직 확정되지 않아 판정이 바뀔 수 있어요. "
            "정확한 판단은 장 마감(15:30) 이후에 하세요.")

with st.form("입력"):
    입력 = st.text_input("종목명 (여러 개는 쉼표로 구분)", placeholder="예: 삼성전자, 에코프로비엠")
    눌림 = 꽉차게(st.form_submit_button, "판단하기", type="primary")

if 눌림 and 입력.strip():
    st.session_state["검색"] = [x.strip() for x in 입력.split(",") if x.strip()]

for 항목 in st.session_state.get("검색", []):
    try:
        후보 = 후보찾기(항목)
    except Exception as ex:
        st.error(f"종목 목록을 불러오지 못했습니다 ({ex}). 인터넷 연결을 확인하세요.")
        break
    if not 후보:
        st.warning(f"'{항목}' 종목을 찾을 수 없습니다. 이름을 다시 확인하세요.")
        continue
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

with st.expander("판단 기준 자세히 보기"):
    st.markdown(f"""
- **① 한참 올랐나?** 최근 {sc.바닥_기간}거래일(약 6개월) 최저가 대비 +{sc.바닥대비_상승기준*100:.0f}% 이상,
  또는 20일 평균가보다 +{sc.이평선_이격기준*100:.0f}% 이상
- **② 역대급 거래량?** 평소(최근 {sc.평균거래량_기간}일 평균)의 {sc.거래량_배수기준:.0f}배 이상이면서, 상승 시작 후 가장 큰 거래량
- **③ 제자리에서 멈췄나?** 그날 상승률 +{sc.제자리_등락기준*100:.0f}% 이하, 또는 종가가 그날 가격 범위의 아래쪽 절반
- 세 조건이 모두 맞으면 **신호**. 그 뒤 {sc.확인_기간}거래일 안에 종가가 신호일 저가를 깨면 **매도** 판정
- 기준 숫자는 `sell_check.py` 맨 위에서 바꿀 수 있습니다.
""")
st.caption("이 결과는 정해진 룰에 따른 기계적 판정일 뿐, 투자 권유가 아닙니다.")
