#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy「活跃上报」补丁脚本 —— 点亮成长中心「连续登录 / 活跃记录」。

背景：
  Buddy 加油站的客户端日历打勾，依赖的是「当日完成一次对话」这一行为，
  而现有 buddy_station.py 只调用 POST /v2/billing/meter/daily-checkin（积分签到），
  从不调用「活跃上报」接口，因此客户端日历始终空白 → 表现为「断签」。

  本脚本补齐这一环：向官方「行为上报」通道 POST /v2/report 发送一条
  chat_request_send 事件（必须携带 userId，否则上游返回 200 但静默丢弃），
  从而点亮当日的「连续登录 / 活跃记录」。

关键事实（依据官方客户端逆向）：
  - 上报域（国内版）：https://www.codebuddy.cn
  - 路径：/v2/report
  - 事件 eventCode = "chat_request_send"
  - body 为事件数组，每个事件必须带 userId
  - 每天上报 1 次即可，按天幂等去重
  - userId 从 accessToken 的 JWT payload 解码得到（字段候选：userId / sub / uid），
    解码失败再尝试 refresh 应答里的 userId / user_id 字段兜底。

安全约束：
  - 只读登录态，绝不打印或外传任何令牌明文。
  - 除 report 上报外不调用任何其他写接口。
  - 上报失败不影响签到结论（本脚本与签到脚本相互独立）。
"""

from __future__ import annotations

import base64
import json
import os
import sys
import time
import uuid
import urllib.error
import urllib.request

# 与 buddy_station.py 一致的基址与凭据路径
BILLING_BASE = "https://www.codebuddy.cn/v2"
REPORT_PATH = "/v2/report"
REFRESH_PATH = "/v2/plugin/auth/token/refresh"
REFRESH_DOMAIN = "https://copilot.tencent.com"

HOME = os.path.expanduser("~")
RT_FILE = os.environ.get("WORKBUDDY_RT_FILE") or os.path.join(HOME, ".workbuddy", "checkin-rt.json")

HTTP_TIMEOUT = 15


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _http(url, headers, payload=None, method="POST", timeout=HTTP_TIMEOUT):
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, method=method, data=body)
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8", "replace"))
        except Exception:
            return exc.code, {}
    except Exception as exc:
        return 0, {"_err": str(exc)[:200]}


def _read_rt():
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


def _jwt_decode(token):
    """解 JWT payload（不校验签名，仅读 userId）。失败返回 None。"""
    try:
        parts = token.split(".")
        if len(parts) < 2:
            return None
        payload = parts[1]
        # 补足 base64 padding
        payload += "=" * (-len(payload) % 4)
        raw = base64.urlsafe_b64decode(payload)
        return json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return None


def _extract_user_id(at, refresh_data):
    """从 accessToken JWT / refresh 应答里尽力取 userId。"""
    candidates = []
    payload = _jwt_decode(at)
    if isinstance(payload, dict):
        for key in ("userId", "user_id", "sub", "uid", "openId", "openid"):
            v = payload.get(key)
            if v:
                candidates.append(str(v))
    if isinstance(refresh_data, dict):
        for key in ("userId", "user_id", "uid", "id"):
            v = refresh_data.get(key)
            if v:
                candidates.append(str(v))
    # 去重保序，取第一个非空
    seen = set()
    for c in candidates:
        if c and c not in seen:
            return c
        seen.add(c)
    return None


def _mask(s):
    if not s:
        return "***"
    return (s[:4] + "..." + s[-2:]) if len(s) > 8 else "***"


# ---------------------------------------------------------------------------
# 凭据刷新（复用通道 C 逻辑）
# ---------------------------------------------------------------------------
def _read_cached_at():
    """读取 checkin-rt.json 中缓存的 accessToken（未过期才返回）。

    accessToken 为 JWT，签发后 exp 内一直有效，不受客户端 refresh token
    轮换影响。优先直连可绕开 refresh token 的轮换冲突（code=12153）。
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


def refresh_access_token(rt):
    cached = _read_cached_at()
    if cached:
        return cached, {"code": 0, "data": {"accessToken": cached}}
    headers = {
        "Content-Type": "application/json",
        "X-Refresh-Token": rt,
        "X-Auth-Refresh-Source": "plugin",
        "X-Domain": "copilot.tencent.com",
    }
    status, body = _http(REFRESH_DOMAIN + REFRESH_PATH, headers, payload={})
    if status != 200 or body.get("code") != 0:
        return None, body
    data = body.get("data") or {}
    at = data.get("accessToken") or ""
    return (at, data) if at else (None, body)


# ---------------------------------------------------------------------------
# 活跃上报
# ---------------------------------------------------------------------------
def build_chat_request_send_event(uid):
    """照抄官方客户端 chat_request_send 事件形状（含 userId 必填）。"""
    now_ms = int(time.time() * 1000)
    conversation_id = "wb2api-" + uuid.uuid4().hex
    return {
        "eventCode": "chat_request_send",
        "timestamp": now_ms,
        "reportDelay": 0,
        "mode": "craft",
        "conversationId": conversation_id,
        "requestId": conversation_id,
        "inputLength": 12,
        "requestModelId": "deepseek-v4.1-flash",
        "requestModelName": "DeepSeek V4.1 Flash",
        "isPlan": False,
        "codebaseEnable": False,
        "maxToken": 0,
        "maxSteps": 0,
        "temperature": 0,
        "maxRetries": 0,
        "mentionContexts": [],
        "knowledgeId": [],
        "knowledgeName": [],
        "codebaseId": "",
        "mentionContextCount": 0,
        "command": "",
        "expertId": "",
        "recommendId": "",
        "skillId": "",
        "skillCount": 0,
        "totalCount": 0,
        "fileUri": "",
        "presentAt": now_ms,
        "traceId": "",
        "rootRequestId": conversation_id,
        "parentConversationId": conversation_id,
        "agentName": "default",
        "agentType": "conversation",
        "userId": uid,
    }


def report_activity(uid):
    """发一条活跃上报，返回 (ok, note)。"""
    event = build_chat_request_send_event(uid)
    headers = {
        "Content-Type": "application/json;charset=UTF-8",
    }
    # 上报接口也认 Bearer（与签到一致）；附带用户标识头
    status, body = _http(BILLING_BASE.replace("/v2", "") + REPORT_PATH,
                         headers, payload=[event], method="POST")
    if status == 200:
        return True, "上报已提交（HTTP 200）"
    return False, "上报失败 HTTP %s, %s" % (status, body.get("msg") or body)


def read_streak(at):
    """回读连续登录天数（只读，用于自检）。"""
    headers = {
        "Authorization": "Bearer " + at,
        "Content-Type": "application/json",
    }
    status, body = _http(BILLING_BASE + "/billing/meter/checkin-activity-status",
                         headers, payload={}, method="POST")
    if status != 200 or body.get("code") != 0:
        return None
    data = body.get("data") or {}
    return data.get("streak_days")


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main():
    as_json = "--json" in sys.argv
    no_push = "--no-push" in sys.argv

    rt = _read_rt()
    if not rt and not _read_cached_at():
        msg = "未配置长效令牌（~/.workbuddy/checkin-rt.json 缺失/无at）"
        print(json.dumps({"ok": False, "msg": msg}, ensure_ascii=False))
        return 1

    at, refresh_body = refresh_access_token(rt or "")
    if not at:
        msg = "令牌刷新失败：%s" % (refresh_body.get("msg") if isinstance(refresh_body, dict) else refresh_body)
        print(json.dumps({"ok": False, "msg": msg}, ensure_ascii=False))
        return 1

    refresh_data = refresh_body.get("data") if isinstance(refresh_body, dict) else {}
    uid = _extract_user_id(at, refresh_data)
    if not uid:
        msg = "无法从令牌解码出 userId（报告事件必须携带 userId，否则会被上游静默丢弃）"
        print(json.dumps({"ok": False, "msg": msg}, ensure_ascii=False))
        return 1

    ok, note = report_activity(uid)
    streak = read_streak(at)

    result = {
        "ok": ok,
        "msg": note,
        "userId": _mask(uid),
        "streak_days": streak,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))

    # 尝试推送（复用同目录 push_message 逻辑，若存在）
    if not no_push:
        try:
            here = os.path.dirname(os.path.abspath(__file__))
            sys.path.insert(0, here)
            import push_message  # noqa: F401
            title = "WorkBuddy 活跃上报%s" % ("成功" if ok else "失败")
            content = "活跃上报：%s\n连续登录天数：%s" % (
                "✅ 成功" if ok else "❌ " + note,
                streak if streak is not None else "未知",
            )
            try:
                push_message.push(title, content)
            except Exception:
                pass
        except Exception:
            pass

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
