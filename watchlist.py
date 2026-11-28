# -*- coding: utf-8 -*-
"""
알림 받을 관심종목 저장소

Streamlit 앱은 재시작하면 파일이 사라지므로, 관심종목은 내 GitHub 계정의
'비밀 Gist'(공개 목록에 안 나오는 메모장) 하나에 저장합니다.
앱(등록·해제)과 GitHub Actions(매일 신호 검사 후 메일 발송)가 같은 Gist 를 읽고 씁니다.

필요한 설정: GitHub 토큰(gist 권한)
  - 배포 앱    : Streamlit Secrets 에   gist_token = "ghp_..."
  - GitHub 작업: 저장소 Settings → Secrets → Actions 에   GIST_TOKEN
  - 토큰이 없으면(내 PC) 같은 폴더의 watchlist.json 파일에 저장

저장 모양:
  { "user@gmail.com": { "종목": {"005930": "삼성전자"}, "매수": true, "매도": true,
                        "문자": false, "전화": "01012345678" } }
"""
import json
import os

import requests

파일명 = "stocker_watchlist.json"
설명 = "stocker 매매신호 알림 관심종목 (앱이 자동으로 관리합니다. 지우지 마세요)"
API = "https://api.github.com"
_로컬파일 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "watchlist.json")
_gist_id = None


def _토큰():
    t = os.environ.get("GIST_TOKEN", "").strip()
    if t:
        return t
    try:
        import streamlit as st
        return str(st.secrets.get("gist_token", "")).strip() or None
    except Exception:
        return None


def 사용가능():
    """Gist 저장소 설정 여부 (False 면 내 PC 파일에 저장)"""
    return bool(_토큰())


def _헤더(t):
    return {"Authorization": f"Bearer {t}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


def _gist_찾기(t, 만들기=False):
    """내 Gist 중 관심종목 파일이 든 것을 찾음 (없으면 만들기)"""
    global _gist_id
    if _gist_id:
        return _gist_id
    for page in range(1, 11):
        r = requests.get(f"{API}/gists", headers=_헤더(t), params={"per_page": 100, "page": page}, timeout=20)
        r.raise_for_status()
        목록 = r.json()
        for g in 목록:
            if 파일명 in (g.get("files") or {}):
                _gist_id = g["id"]
                return _gist_id
        if len(목록) < 100:
            break
    if not 만들기:
        return None
    r = requests.post(f"{API}/gists", headers=_헤더(t), timeout=20,
                      json={"description": 설명, "public": False, "files": {파일명: {"content": "{}"}}})
    r.raise_for_status()
    _gist_id = r.json()["id"]
    return _gist_id


def 불러오기():
    t = _토큰()
    if not t:
        try:
            with open(_로컬파일, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
    gid = _gist_찾기(t)
    if not gid:
        return {}
    r = requests.get(f"{API}/gists/{gid}", headers=_헤더(t), timeout=20)
    r.raise_for_status()
    f = r.json()["files"].get(파일명) or {}
    내용 = f.get("content") or ""
    if f.get("truncated"):
        내용 = requests.get(f["raw_url"], headers=_헤더(t), timeout=20).text
    return json.loads(내용 or "{}")


def 저장(data):
    글 = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True)
    t = _토큰()
    if not t:
        with open(_로컬파일, "w", encoding="utf-8") as f:
            f.write(글)
        return
    gid = _gist_찾기(t, 만들기=True)
    r = requests.patch(f"{API}/gists/{gid}", headers=_헤더(t), timeout=20,
                       json={"files": {파일명: {"content": 글}}})
    r.raise_for_status()


# ─────────────────────────────────────────────
# 한 사람 단위로 다루기
# ─────────────────────────────────────────────
def _기본():
    return {"종목": {}, "매수": True, "매도": True, "문자": False, "전화": ""}


def 번호_정리(번호):
    """휴대폰 번호를 01012345678 모양으로. 올바르지 않으면 빈 글자"""
    import re
    n = re.sub(r"[^0-9]", "", str(번호 or ""))
    return n if re.fullmatch(r"01[016789][0-9]{7,8}", n) else ""


def 내설정(data, email):
    return {**_기본(), **(data.get(email) or {})}


def 바꾸기(email, 함수):
    """최신 내용을 읽어 함수로 고친 뒤 저장하고, 고친 전체 내용을 돌려줌"""
    data = 불러오기()
    설정 = 내설정(data, email)
    함수(설정)
    if 설정["종목"] or 설정["전화"] or not (설정["매수"] and 설정["매도"]):
        data[email] = 설정
    else:
        data.pop(email, None)
    저장(data)
    return data
