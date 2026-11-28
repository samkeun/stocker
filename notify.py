# -*- coding: utf-8 -*-
"""
매일 장 마감 후 관심종목의 매수·매도 신호를 검사해 이메일로 알려 줌
(GitHub Actions 가 평일 오후 4시 40분쯤 자동 실행 — .github/workflows/notify.yml)

필요한 환경변수 (GitHub 저장소 Settings → Secrets and variables → Actions):
  GIST_TOKEN          관심종목 저장소(Gist) 토큰 — Streamlit 의 gist_token 과 같은 값
  GMAIL_USER          보내는 Gmail 주소
  GMAIL_APP_PASSWORD  그 Gmail 의 '앱 비밀번호' 16자리
문자(유료, 솔라피) — 세 개 모두 있어야 문자 발송:
  SOLAPI_API_KEY      솔라피 API Key
  SOLAPI_API_SECRET   솔라피 API Secret
  SOLAPI_FROM         솔라피에 등록한 발신번호 (예: 01012345678)
선택:
  APP_URL             메일에 넣을 앱 주소
  TEST_MODE=true      신호가 없어도 등록된 모든 사람에게 테스트 메일 발송
  FORCE=true          오늘이 휴장일이라도 마지막 거래일 기준으로 검사

공개 저장소라 실행 기록이 누구에게나 보이므로, 이메일 주소는 기록에 남기지 않습니다.
"""
import html
import os
import smtplib
import ssl
import sys
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sell_check as sc
import watchlist as wl

APP_URL = os.environ.get("APP_URL", "https://samkeun.github.io/stocker/")
TEST = os.environ.get("TEST_MODE", "").lower() == "true"
FORCE = os.environ.get("FORCE", "").lower() == "true"
원 = sc.원


def 가리기_번호(번호):
    return 번호[:3] + "-****-" + 번호[-4:]


def 바이트(글):
    return len(글.encode("euc-kr", errors="replace"))


def 짧게(제목):
    """문자용 짧은 이름"""
    if 제목.startswith("매수 신호 · 주의"):
        return "매수(주의)"
    if 제목.startswith("매수"):
        return "매수신호"
    if 제목.startswith("매도 신호 확인"):
        return "매도확인" + ("(강)" if "강한" in 제목 else "")
    return "매도신호"


def 문자_내용(알림들):
    """단문(한글 45자, 18원) 안에 들어가게 짧게. 길면 자동으로 장문(45원)"""
    if not 알림들:
        return "[매매신호] 알림 테스트입니다. 문자 알림이 정상 도착합니다."
    글 = "[매매신호] " + ", ".join(f"{a[0]} {짧게(a[3])}" for a in 알림들)
    if 바이트(글 + " 메일참고") <= 90:
        글 += " 메일참고"
    return 글


def 문자_보내기(보낼문자):
    키 = os.environ.get("SOLAPI_API_KEY", "").strip()
    비밀 = os.environ.get("SOLAPI_API_SECRET", "").strip()
    발신 = os.environ.get("SOLAPI_FROM", "").replace("-", "").strip()
    if not 보낼문자:
        return
    if not (키 and 비밀 and 발신):
        print(f"문자 {len(보낼문자)}건 대기 — 솔라피 설정(SOLAPI_API_KEY/SECRET/FROM)이 없어 보내지 않음")
        return
    from solapi import SolapiMessageService
    from solapi.model import RequestMessage
    서비스 = SolapiMessageService(api_key=키, api_secret=비밀)
    for 번호, 글 in 보낼문자:
        try:
            서비스.send(RequestMessage(from_=발신, to=번호, text=글))
            print(f"문자 발송: {가리기_번호(번호)} ({'단문' if 바이트(글) <= 90 else '장문'})")
        except Exception as ex:
            print(f"문자 발송 실패: {가리기_번호(번호)} ({str(ex)[:200]})")


def 가리기(email):
    아이디, _, 도메인 = email.partition("@")
    return 아이디[:2] + "***@" + 도메인


# ─────────────────────────────────────────────
# 오늘(마지막 거래일) 새로 생긴 신호 찾기 — 앱 화면의 판정과 같은 기준
# ─────────────────────────────────────────────
def 오늘_신호(df, 코드=None):
    """[(종류 '매수'/'매도', 제목, 설명), ...]"""
    결과 = []
    마지막 = df.index[-1]

    _, 신호 = sc.판단_매수(df)
    if 신호 and 신호[1]["날짜"] == 마지막:
        r = 신호[1]
        시장 = None
        try:
            if 코드:
                시장 = sc.시장_상황(sc.지수_불러오기(sc.시장_구분(코드)), r["날짜"])
        except Exception:
            시장 = None
        if 시장 and 시장["강세"]:
            결과.append(("매수", "매수 신호 · 주의 (시장은 멀쩡한데 이 종목만 폭락)",
                       f"오늘 세 조건이 모두 맞았지만 시장 지수는 {sc.시장필터_기간}일 평균선 위입니다. "
                       "회사 자체 악재일 수 있어 백테스트상 성과가 나빴던 유형입니다. 뉴스·공시를 먼저 확인하세요."))
        else:
            결과.append(("매수", "매수 신호 발생",
                       f"오늘 세 조건이 모두 맞았습니다 (종가 {원(r['종가'])}). "
                       f"나눠서 사고, 종가가 오늘 저가 {원(r['저가'])} 아래로 크게 내려가면 다시 판단하세요."))

    _, 신호 = sc.판단(df)
    if 신호:
        i, r = 신호
        if r["날짜"] == 마지막:
            결과.append(("매도", "매도 신호 발생 (확인 중)",
                       f"오늘 세 조건이 모두 맞았습니다 (종가 {원(r['종가'])}). "
                       f"앞으로 {sc.확인_기간}거래일 동안 종가가 오늘 저가 {원(r['저가'])} 아래로 내려가면 매도."))
        else:
            확인구간 = df.iloc[i + 1:].head(sc.확인_기간)
            이탈 = 확인구간[확인구간["Close"] < r["저가"]]
            if len(이탈) and 이탈.index[0] == 마지막:
                강함 = r.get("강한신호", False)
                결과.append(("매도", "매도 신호 확인 완료" + (" · 강한 신호" if 강함 else " · 보통 강도"),
                           f"{r['날짜']:%m월 %d일} 신호 이후 오늘 종가({원(df['Close'].iloc[-1])})가 "
                           f"그날 저가 {원(r['저가'])} 아래로 내려갔습니다. 룰대로라면 "
                           + ("절반 이상 매도할 때입니다." if 강함 else "일부(1/3 정도) 매도할 때입니다.")))
    return 결과


# ─────────────────────────────────────────────
# 메일
# ─────────────────────────────────────────────
def 메일_본문(알림들, 종목수, 테스트):
    줄들 = []
    for 이름, 코드, 종류, 제목, 설명, 종가 in 알림들:
        색 = "#1565c0" if 종류 == "매수" else "#d32f2f"
        줄들.append(
            f"<tr><td style='padding:12px;border-bottom:1px solid #eee'>"
            f"<div style='font-size:17px;font-weight:700'>{html.escape(이름)} "
            f"<span style='color:#999;font-size:13px'>{코드}</span></div>"
            f"<div style='color:{색};font-weight:700;margin:4px 0'>{'🔵' if 종류 == '매수' else '🔴'} "
            f"{html.escape(제목)}</div>"
            f"<div style='color:#444;font-size:14px;line-height:1.5'>{html.escape(설명)}</div></td></tr>")
    if 테스트 and not 알림들:
        줄들.append("<tr><td style='padding:12px;color:#444'>테스트 메일입니다. 알림이 제대로 도착합니다. "
                  f"현재 알림 종목 {종목수}개 중 오늘 새로 뜬 신호는 없습니다.</td></tr>")
    return (
        "<div style='font-family:-apple-system,\"Malgun Gothic\",sans-serif;max-width:560px'>"
        "<h2 style='margin:0 0 8px'>📊 매매 신호 알림</h2>"
        f"<div style='color:#777;font-size:13px;margin-bottom:8px'>장 마감 기준 · 알림 종목 {종목수}개</div>"
        f"<table style='width:100%;border-collapse:collapse'>{''.join(줄들)}</table>"
        f"<p style='margin:16px 0'><a href='{html.escape(APP_URL)}' style='background:#152036;color:#fff;"
        "padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:700'>앱에서 자세히 보기</a></p>"
        "<div style='color:#999;font-size:12px;line-height:1.5'>규칙에 따른 참고 신호이며 투자 판단의 책임은 본인에게 있습니다.<br>"
        "알림 종목은 앱의 '🔔 내 알림 종목'에서 바꿀 수 있습니다.</div></div>")


def 보내기(서버, 보내는사람, 받는사람, 제목, 본문):
    m = MIMEText(본문, "html", "utf-8")
    m["Subject"] = Header(제목, "utf-8")
    m["From"] = formataddr((str(Header("매매 신호 판단기", "utf-8")), 보내는사람))
    m["To"] = 받는사람
    서버.sendmail(보내는사람, [받는사람], m.as_string())


def main():
    사용자 = os.environ.get("GMAIL_USER", "").strip()
    비번 = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    if not (사용자 and 비번):
        sys.exit("GMAIL_USER / GMAIL_APP_PASSWORD 설정이 없습니다.")
    if not wl.사용가능():
        sys.exit("GIST_TOKEN 설정이 없습니다.")

    data = wl.불러오기()
    if not data:
        print("관심종목 저장소(Gist)가 비어 있거나 없습니다 — 앱에서 종목을 먼저 등록하세요. "
              "(등록했는데도 이렇다면 Streamlit 의 gist_token 과 이 GIST_TOKEN 이 같은 계정 토큰인지 확인)")
    사람들 = {e: wl.내설정(data, e) for e in data if "@" in e}
    print(f"알림 등록 {len(사람들)}명")
    if not 사람들:
        return

    오늘 = pd.Timestamp.now(tz="Asia/Seoul").normalize().tz_localize(None)
    신호들, 주가실패 = {}, 0
    for 코드 in sorted({c for s in 사람들.values() for c in s["종목"]}):
        try:
            df = sc.주가_불러오기(코드)
        except Exception as ex:
            주가실패 += 1
            print(f"  {코드}: 주가를 불러오지 못함 ({ex})")
            continue
        if len(df) <= sc.바닥_기간 + 1:
            continue
        if df.index[-1].normalize() != 오늘 and not FORCE:
            print(f"  {코드}: 마지막 거래일 {df.index[-1]:%Y-%m-%d} — 오늘 데이터가 아니라 건너뜀(휴장일?)")
            continue
        신호들[코드] = 오늘_신호(df, 코드)
        if 신호들[코드]:
            print(f"  {코드}: " + ", ".join(t for _, t, _ in 신호들[코드]))
    print(f"검사 {len(신호들)}종목, 실패 {주가실패}종목")

    보낼것, 보낼문자 = [], []
    for email, s in 사람들.items():
        알림들 = [(이름, 코드, 종류, 제목, 설명, None)
                for 코드, 이름 in s["종목"].items()
                for 종류, 제목, 설명 in 신호들.get(코드, [])
                if s.get(종류, True)]
        if 알림들 or TEST:
            if 알림들:
                첫 = f"{알림들[0][0]} {알림들[0][3]}"
                메일제목 = f"[매매신호] {첫}" + (f" 외 {len(알림들) - 1}건" if len(알림들) > 1 else "")
            else:
                메일제목 = "[매매신호] 알림 테스트"
            보낼것.append((email, 메일제목, 메일_본문(알림들, len(s["종목"]), TEST)))
            if s.get("문자") and wl.번호_정리(s.get("전화", "")):
                보낼문자.append((wl.번호_정리(s["전화"]), 문자_내용(알림들)))

    if not 보낼것:
        print("오늘 보낼 알림 없음")
        return
    문자_보내기(보낼문자)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context()) as 서버:
        서버.login(사용자, 비번)
        for email, 제목, 본문 in 보낼것:
            try:
                보내기(서버, 사용자, email, 제목, 본문)
                print(f"발송: {가리기(email)}")
            except Exception as ex:
                print(f"발송 실패: {가리기(email)} ({ex})")


if __name__ == "__main__":
    main()
