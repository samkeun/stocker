# -*- coding: utf-8 -*-
"""
로그인 (관리자가 허용한 이메일만 접근)

설정은 Streamlit Secrets 에 둡니다. 절대 GitHub 에 올리지 마세요.
  - 배포 앱: share.streamlit.io → 앱 메뉴(⋮) → Settings → Secrets
  - 내 PC  : D:\\stock\\.streamlit\\secrets.toml

예시:
    login_secret = "아무렇게나 길게 친 문자열 (40자 이상 권장)"
    pwa_origin = "https://samkeun.github.io"

    [users]
    "teacher@example.com" = "pbkdf2$200000$...."   # 비밀번호_만들기.bat 로 만든 값 (권장)
    "student@example.com" = "그냥비밀번호도가능"      # 평문도 동작하지만 덜 안전

사용자를 빼려면 [users] 에서 그 줄을 지우면 됩니다 (기억된 로그인도 즉시 무효).
"""
import base64
import hashlib
import hmac
import os
import time

import streamlit as st

기억_일수 = 30
최대_실패 = 5
잠금_분 = 10


# ─────────────────────────────────────────────
# 비밀번호
# ─────────────────────────────────────────────
def 비밀번호_해시(비밀번호: str, 반복=200_000) -> str:
    salt = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", 비밀번호.encode(), salt, 반복)
    return f"pbkdf2${반복}${salt.hex()}${h.hex()}"


def 비밀번호_확인(입력: str, 저장값: str) -> bool:
    저장값 = str(저장값)
    if 저장값.startswith("pbkdf2$"):
        try:
            _, 반복, salt, h = 저장값.split("$")
            계산 = hashlib.pbkdf2_hmac("sha256", 입력.encode(), bytes.fromhex(salt), int(반복))
            return hmac.compare_digest(계산.hex(), h)
        except Exception:
            return False
    return hmac.compare_digest(입력.encode(), 저장값.encode())


# ─────────────────────────────────────────────
# 설정 읽기
# ─────────────────────────────────────────────
def _설정():
    try:
        users = {str(k).strip().lower(): v for k, v in dict(st.secrets.get("users", {})).items()}
        secret = str(st.secrets.get("login_secret", ""))
        origin = str(st.secrets.get("pwa_origin", "https://samkeun.github.io"))
    except Exception:          # secrets.toml 자체가 없을 때
        users, secret, origin = {}, "", "https://samkeun.github.io"
    return users, secret, origin


def _로컬_실행():
    try:
        host = st.context.headers.get("Host", "")
    except Exception:
        return False
    return host.startswith(("localhost", "127.0.0.1"))


# ─────────────────────────────────────────────
# 로그인 기억 토큰 (PWA용)
# ─────────────────────────────────────────────
def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def 토큰_만들기(email: str, secret: str) -> str:
    만료 = int(time.time()) + 기억_일수 * 86400
    본문 = f"{email}|{만료}".encode()
    서명 = hmac.new(secret.encode(), 본문, hashlib.sha256).digest()
    return _b64(본문) + "." + _b64(서명)


def 토큰_확인(token: str, secret: str, users: dict):
    try:
        본문_s, 서명_s = token.split(".")
        본문 = _unb64(본문_s)
        if not hmac.compare_digest(hmac.new(secret.encode(), 본문, hashlib.sha256).digest(),
                                   _unb64(서명_s)):
            return None
        email, 만료 = 본문.decode().rsplit("|", 1)
        if int(만료) < time.time() or email not in users:
            return None
        return email
    except Exception:
        return None


def _상위창에_보내기(메시지: dict, origin: str):
    """PWA 껍데기(상위 창)에 로그인 정보 전달. 지정한 주소(origin)에만 보냄."""
    import json
    import streamlit.components.v1 as components
    components.html(
        f"<script>try{{window.top.postMessage({json.dumps(메시지)}, {json.dumps(origin)});}}catch(e){{}}</script>",
        height=0)


# ─────────────────────────────────────────────
# 실패 횟수 제한 (모든 접속자 공통)
# ─────────────────────────────────────────────
@st.cache_resource
def _실패기록():
    return {}


def _잠김(email):
    기록 = _실패기록().get(email)
    return bool(기록 and 기록[0] >= 최대_실패 and time.time() - 기록[1] < 잠금_분 * 60)


def _실패(email):
    d = _실패기록()
    횟수, 시각 = d.get(email, (0, 0))
    if time.time() - 시각 > 잠금_분 * 60:
        횟수 = 0
    d[email] = (횟수 + 1, time.time())


# ─────────────────────────────────────────────
# 화면
# ─────────────────────────────────────────────
def 로그인_필요():
    """로그인된 이메일을 돌려줌. 로그인 전이면 로그인 화면을 보여주고 여기서 멈춤."""
    users, secret, origin = _설정()
    ss = st.session_state

    # 로그아웃 직후: PWA에 기억된 로그인 지우기
    if ss.pop("방금_로그아웃", False):
        _상위창에_보내기({"type": "maemae-logout"}, origin)

    if ss.get("로그인_이메일") in users:
        if ss.pop("토큰_보내기", False) and secret:
            _상위창에_보내기({"type": "maemae-login", "token": 토큰_만들기(ss["로그인_이메일"], secret)},
                         origin)
        return ss["로그인_이메일"]

    if not users:
        if _로컬_실행():
            st.caption("🔓 내 PC에서 실행 중이고 로그인 설정이 없어 로그인 없이 엽니다.")
            return "로컬 사용자"
        st.error("로그인 설정이 아직 없습니다. 관리자는 Streamlit Secrets에 허용 이메일을 등록하세요.")
        st.stop()

    # PWA가 기억해 둔 로그인
    token = st.query_params.get("t")
    if token and secret:
        email = 토큰_확인(token, secret, users)
        if email:
            ss["로그인_이메일"] = email
            return email

    st.markdown("#### 🔒 로그인")
    st.caption("관리자가 허용한 이메일만 사용할 수 있습니다.")
    with st.form("로그인"):
        email = st.text_input("이메일", placeholder="example@gmail.com").strip().lower()
        pw = st.text_input("비밀번호", type="password")
        try:
            눌림 = st.form_submit_button("로그인", type="primary", width="stretch")
        except TypeError:
            눌림 = st.form_submit_button("로그인", type="primary", use_container_width=True)
    if 눌림:
        if _잠김(email):
            st.error(f"로그인 실패가 너무 많습니다. {잠금_분}분 뒤에 다시 시도하세요.")
        elif email in users and 비밀번호_확인(pw, users[email]):
            _실패기록().pop(email, None)
            ss["로그인_이메일"] = email
            ss["토큰_보내기"] = True
            st.rerun()
        else:
            _실패(email)
            time.sleep(1)
            st.error("이메일 또는 비밀번호가 맞지 않거나, 허용되지 않은 이메일입니다.")
    st.stop()


def 로그아웃_버튼(email):
    if email == "로컬 사용자":
        return
    c1, c2 = st.columns([3, 1])
    c1.caption(f"👤 {email}")
    if c2.button("로그아웃", key="로그아웃"):
        st.session_state.pop("로그인_이메일", None)
        st.session_state["방금_로그아웃"] = True
        st.query_params.clear()
        st.rerun()
