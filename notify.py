# -*- coding: utf-8 -*-
"""
매일 장 마감 후 관심종목의 매수·매도 신호를 검사해 이메일로 알려 줌
(GitHub Actions 가 평일 오후 4시 40분쯤 자동 실행 — .github/workflows/notify.yml)

필요한 환경변수 (GitHub 저장소 Settings → Secrets and variables → Actions):
  GIST_TOKEN          관심종목 저장소(Gist) 토큰 — Streamlit 의 gist_token 과 같은 값
  GMAIL_USER          보내는 Gmail 주소
  GMAIL_APP_PASSWORD  그 Gmail 의 '앱 비밀번호' 16자리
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
    if 신호:
        r = 신호[1]
        시장 = None
        try:
            if 코드:
                시장 = sc.시장_상황(sc.지수_불러오기(sc.시장_구분(코드)), r["날짜"])
        except Exception:
            시장 = None
        상태 = sc.매수_단계(df, 신호, 시장)
        단계 = 상태["단계"]
        if r["날짜"] == 마지막:
            if 단계 == "시장강세" and 시장.get("고점대비", 0) <= sc.시장급락_기준:
                결과.append(("매수", "매수 신호 · 주의 (시장이 이제 막 빠지기 시작한 때)",
                           f"오늘 세 조건이 모두 맞았지만 시장 지수가 아직 {sc.시장필터_기간}일 평균선 위입니다 "
                           f"(고점 대비 {sc.퍼센트(시장['고점대비'])}). 백테스트상 성과가 들쭉날쭉했던 유형이라 서두르지 마세요."))
            elif 단계 == "시장강세":
                결과.append(("매수", "매수 신호 · 주의 (시장은 멀쩡한데 이 종목만 폭락)",
                           f"오늘 세 조건이 모두 맞았지만 시장 지수는 {sc.시장필터_기간}일 평균선 위입니다. "
                           "회사 자체 악재일 수 있어 백테스트상 성과가 나빴던 유형입니다. 뉴스·공시를 먼저 확인하세요."))
            elif 단계 == "시장약세":
                결과.append(("매수", "매수 신호 · 주의 (시장이 크게 빠진 때가 아님)",
                           f"오늘 세 조건이 모두 맞았지만 시장 지수가 6개월 고점 대비 {sc.퍼센트(시장['고점대비'])}로 "
                           "크게 빠진 상태가 아닙니다. 백테스트상 이런 경우는 그냥 많이 떨어진 종목만도 못했습니다."))
            else:
                결과.append(("매수", "매수 신호 발생",
                           f"오늘 세 조건이 모두 맞았습니다 (종가 {원(r['종가'])}). 절반만 먼저 사고, "
                           f"앞으로 {sc.추가매수_기간}거래일 안에 종가가 오늘 저가 {원(r['저가'])} 아래로 내려오면 "
                           "그날 나머지 절반을 사는 게 과거에 더 좋았습니다."))
        elif 단계 == "2차매수":
            결과.append(("매수", "2차 매수 기회 (신호일 저가 아래로 내려옴)",
                       f"{r['날짜']:%m월 %d일} 매수 신호 이후 오늘 종가({원(df['Close'].iloc[-1])})가 그날 저가 "
                       f"{원(r['저가'])} 아래로 처음 내려왔습니다. 백테스트상 이날 산 경우가 신호일에 산 것보다 좋았습니다. "
                       "나눠 사기로 했다면 나머지 절반을 살 때입니다."))

    _, 신호 = sc.판단(df)
    if 신호:
        i, r = 신호
        상태 = sc.매도_단계(df, 신호)
        # 보통 강도 신호는 백테스트상 매도 효과가 없어 알림을 보내지 않음
        if 상태["강함"]:
            if r["날짜"] == 마지막:
                결과.append(("매도", "강한 매도 신호 발생 (확인 중)",
                           f"오늘 세 조건이 모두 맞은 강한 신호입니다 (종가 {원(r['종가'])}). "
                           f"앞으로 {sc.확인_기간}거래일 동안 종가가 오늘 저가 {원(r['저가'])} 아래로 내려가면 매도."))
            elif 상태["단계"] == "확인완료" and 상태["이탈일"] == 마지막:
                결과.append(("매도", "매도 신호 확인 완료 · 강한 신호",
                           f"{r['날짜']:%m월 %d일} 강한 신호 이후 오늘 종가({원(df['Close'].iloc[-1])})가 "
                           f"그날 저가 {원(r['저가'])} 아래로 내려갔습니다. 룰대로라면 절반 이상 매도할 때입니다."))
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

    보낼것 = []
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

    if not 보낼것:
        print("오늘 보낼 알림 없음")
        return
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
