#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy 登录令牌「自检 + 失效告警」守卫脚本。

背景：
  WorkBuddy 签到脚本走通道 C（~/.workbuddy/checkin-rt.json 里的长效 refresh
  token）。用户一旦在客户端重新登录，服务端会轮换作废旧的 refresh token，
  导致青龙里的旧 token 报 `refresh token is invalid`（如 code=12153），
  签到随之失败。原流程推送的是笼统的「签到❌失败」，用户看不出根因。

  本脚本作为每日任务的「前置闸门」，独立地：
    1) 解码 refresh token 的 JWT payload，读取 exp 判断剩余有效期；
    2) 实调 refresh 接口，验证 token 是否真的有效；
    3) 命中「已失效」或「临期」时，用 Server 酱推送一条**明确、可操作**的告警，
       而非笼统的失败提示。

用法：
    python3 wbd_token_guard.py --json [--no-push] [--warn-days 3]

输出（--json）：单行 JSON，字段：
    ok           : bool   令牌当前是否可刷新出接口令牌
    expired      : bool   是否已失效（无法刷新）
    exp_ts       : int    令牌过期时间戳（秒），解不出则为 null
    exp_days     : number 距过期剩余天数（可为负，null 表示未知）
    near_expiry  : bool   是否临期（剩余 <= warn-days）
    code         : 刷新接口返回的 code（0 表示成功）
    msg          : str    人类可读结论

退出码：0=令牌有效；1=已失效；2=临期预警；3=无法判断（网络/缺文件等）。

安全约束：绝不打印或外传令牌明文；推送内容只含状态与天数，不含令牌。
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

PLUGIN_API = "https://copilot.tencent.com"
REFRESH_PATH = "/v2/plugin/auth/token/refresh"
HOME = os.path.expanduser("~")
RT_FILE = os.environ.get("WORKBUDDY_RT_FILE") or os.path.join(HOME, ".workbuddy", "checkin-rt.json")
HTTP_TIMEOUT = 15


# ---------------------------------------------------------------------------
# 基础工具（与 rt_auth.py 保持一致）
# ---------------------------------------------------------------------------
def read_rt():
    try:
        if not os.path.isfile(RT_FILE):
            return None
        with open(RT_FILE, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if isinstance(obj, dict) and obj.get("rt"):
            return str(obj["rt"]).strip()
    except Exception:
        return None
    return None


def _jwt_payload(token):
    """解 JWT payload（不校验签名）。失败返回 None。"""
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return None
        p = parts[1]
        p += "=" * (-len(p) % 4)
        return json.loads(base64.urlsafe_b64decode(p).decode("utf-8", "replace"))
    except Exception:
        return None


def _read_cached_at():
    """读取 checkin-rt.json 中缓存的 accessToken（未过期才返回）。

    accessToken 为 JWT，签发后 exp 内一直有效，不受客户端 refresh token
    轮换影响。若定时任务已同步有效 at/at_exp，则优先直连，彻底绕开
    refresh token 的轮换冲突。
    """
    try:
        if not os.path.isfile(RT_FILE):
            return None
        with open(RT_FILE, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if not isinstance(obj, dict):
            return None
        at = obj.get("at")
        at_exp = obj.get("at_exp")
        if at and isinstance(at_exp, (int, float)) and at_exp > time.time() + 120:
            return str(at).strip()
    except Exception:
        pass
    return None

def refresh_token(rt):
    """用长效令牌换接口令牌，返回接口原始应答 dict。"""
    cached = _read_cached_at()
    if cached:
        return {"code": 0, "data": {"accessToken": cached}}
    req = urllib.request.Request(PLUGIN_API + REFRESH_PATH, data=b"{}", method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Refresh-Token", rt)
    req.add_header("X-Auth-Refresh-Source", "plugin")
    req.add_header("X-Domain", "copilot.tencent.com")
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            return json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8", "replace"))
        except Exception:
            return {"code": -1, "msg": "HTTP %s" % e.code}
    except Exception as e:
        return {"code": -1, "msg": str(e)[:200]}


# ---------------------------------------------------------------------------
# Server 酱推送（复用 wbd_push.py 的 sendkey 来源约定）
# ---------------------------------------------------------------------------
def _load_sendkey():
    key = (os.environ.get("SERVERCHAN_SENDKEY") or "").strip()
    if key:
        return key
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(here, "serverchan.json"),
              os.path.join(here, "..", "serverchan.json")):
        try:
            with open(p, "r", encoding="utf-8") as f:
                return str(json.load(f).get("sendkey") or "").strip()
        except Exception:
            continue
    return ""


def _push(title, desp):
    key = _load_sendkey()
    if not key:
        print("[guard] 未找到 Server 酱 sendkey，跳过推送", file=sys.stderr)
        return False
    data = json.dumps({"title": title, "desp": desp}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        "https://sctapi.ftqq.com/%s.send" % key, data=data, method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:
            body = resp.read().decode("utf-8", "replace")
            return '"code":0' in body.replace(" ", "")
    except Exception as e:
        print("[guard] 推送异常：%s" % str(e)[:120], file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
def main():
    args = sys.argv[1:]
    as_json = "--json" in args
    no_push = "--no-push" in args
    warn_days = 3
    for i, a in enumerate(args):
        if a == "--warn-days" and i + 1 < len(args):
            try:
                warn_days = int(args[i + 1])
            except ValueError:
                pass

    rt = read_rt()
    if not rt:
        msg = "未配置长效令牌（~/.workbuddy/checkin-rt.json 缺失或为空）"
        if as_json:
            print(json.dumps({"ok": False, "expired": False, "exp_ts": None,
                              "exp_days": None, "near_expiry": False,
                              "code": None, "msg": msg}, ensure_ascii=False))
        else:
            print("[guard] " + msg)
        return 3

    # 1) 优先用缓存 accessToken 的 at_exp（直连方案下这才是真实有效期）
    exp_ts = None
    exp_days = None
    try:
        if os.path.isfile(RT_FILE):
            with open(RT_FILE, "r", encoding="utf-8") as f:
                _o = json.load(f)
            _ae = _o.get("at_exp") if isinstance(_o, dict) else None
            if isinstance(_ae, (int, float)):
                exp_ts = int(_ae)
                exp_days = (exp_ts - time.time()) / 86400.0
    except Exception:
        pass
    # 无缓存 at 时回退解码 rt 的 exp
    if exp_ts is None:
        payload = _jwt_payload(rt)
        if isinstance(payload, dict):
            e = payload.get("exp")
            if isinstance(e, (int, float)):
                exp_ts = int(e)
                exp_days = (exp_ts - time.time()) / 86400.0

    # 2) 实调刷新验证有效性
    r = refresh_token(rt)
    code = r.get("code") if isinstance(r, dict) else -1
    data = r.get("data") if isinstance(r, dict) else None
    ok = (code == 0) and isinstance(data, dict) and bool(data.get("accessToken"))

    expired = not ok
    near_expiry = (not expired) and (exp_days is not None) and (exp_days <= warn_days)

    if ok:
        tail = ""
        if exp_days is not None:
            tail = "，剩余 %.1f 天" % exp_days
        msg = "令牌有效%s" % tail
    else:
        detail = (r.get("msg") if isinstance(r, dict) else "") or "未知错误"
        msg = "令牌已失效：code=%s %s" % (code, detail)

    result = {
        "ok": ok,
        "expired": expired,
        "exp_ts": exp_ts,
        "exp_days": round(exp_days, 1) if exp_days is not None else None,
        "near_expiry": near_expiry,
        "code": code,
        "msg": msg,
    }
    if as_json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print("[guard] " + msg)

    # 3) 命中告警条件时推送明确提醒
    pushed = False
    if expired and not no_push:
        title = "⚠️ WorkBuddy 登录令牌已失效"
        desp = ("### ⚠️ WorkBuddy 签到令牌已失效\n\n"
                "> **原因**：code=%s %s\n\n"
                "> **影响**：每日签到/活跃上报/派猫猫将**全部失败**，"
                "客户端日历会断签。\n\n"
                "> **处理**：请在 WorkBuddy 客户端重新登录后，"
                "重新导出令牌并录入青龙（`--export-rt` 再 `--setup-rt`），"
                "或联系我协助重导。\n\n"
                "---\n*由青龙令牌守卫自动检测*"
                % (code, (r.get("msg") if isinstance(r, dict) else "") or "未知"))
        pushed = _push(title, desp)
    elif near_expiry and not no_push:
        title = "🟡 WorkBuddy 登录令牌即将过期"
        desp = ("### 🟡 WorkBuddy 签到令牌即将过期\n\n"
                "> **剩余**：约 %.1f 天\n\n"
                "> **提示**：过期前建议在客户端重新登录并重导令牌，"
                "避免签到断签。\n\n"
                "---\n*由青龙令牌守卫自动检测*" % exp_days)
        pushed = _push(title, desp)

    if pushed:
        print("[guard] 已推送告警", file=sys.stderr)

    if expired:
        return 1
    if near_expiry:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
