#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
WorkBuddy「Buddy 加油站」签到 + 派猫猫旅行结果 → Server 酱（ServerChan）推送

用法:
    python3 wbd_push.py <result.json> [--rc <buddy_station 退出码>] [--guard <guard.json>]

result.json 由 `buddy_station.py checkin --travel-auto --json` 生成。
guard.json（可选）由 `wbd_token_guard.py --json` 生成，用于在推送里点明
「登录令牌已失效/临期」这类根因，避免笼统的「签到失败」提示。

凭据:
    优先读环境变量 SERVERCHAN_SENDKEY；否则读同目录 serverchan.json（0600）:
        {"sendkey": "SCT..."}
    凭据绝不打印、绝不写进日志或推送内容。

退出码:
    签到失败（rc != 0 或 checkin_result.action == "failed"）→ 1
    其它 → 0（旅行阶段失败不影响本结论）
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://sctapi.ftqq.com/%s.send"
HERE = os.path.dirname(os.path.abspath(__file__))
CONF = os.environ.get("WORKBUDDY_SERVERCHAN_FILE") or os.path.join(HERE, "serverchan.json")
TIMEOUT = 15


# --------------------------------------------------------------------------
# 凭据
# --------------------------------------------------------------------------
def load_sendkey():
    key = (os.environ.get("SERVERCHAN_SENDKEY") or "").strip()
    if key:
        return key
    try:
        with open(CONF, "r", encoding="utf-8") as f:
            return str(json.load(f).get("sendkey") or "").strip()
    except Exception:
        return ""


def send_ftqq(key, title, desp):
    """POST 到 Server 酱；返回 (http_code, body 摘要)，绝不回显 key。"""
    data = json.dumps({"title": title, "desp": desp},
                      ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(API % key, data=data, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return resp.getcode(), resp.read().decode("utf-8", "replace")[:400]
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, exc.read().decode("utf-8", "replace")[:400]
        except Exception:
            return exc.code, ""
    except Exception as exc:  # noqa: BLE001
        return None, str(exc)[:200]


# --------------------------------------------------------------------------
# 内容组装
# --------------------------------------------------------------------------
def _s(v, dash="—"):
    return "—" if v is None or v == "" else str(v)


def build_title(rep, ok, guard=None):
    date = time.strftime("%m-%d")
    bal = rep.get("total_credits")
    if guard and guard.get("expired"):
        return "WorkBuddy 签到⚠️令牌失效 %s" % date
    if not ok:
        return "WorkBuddy 签到❌ %s" % date
    tail = "余额 %s" % bal if bal is not None else ""
    return "WorkBuddy 签到✅ %s%s" % (date, (" · " + tail) if tail else "")


def build_desp(rep, ok, guard=None):
    cr = rep.get("checkin_result") or {}
    action = cr.get("action")
    msg = (_s(cr.get("message"), "") if cr.get("message") else "")

    now = time.strftime("%Y-%m-%d %H:%M:%S")
    lines = []
    lines.append("### %s WorkBuddy 每日签到 + 派猫猫" % ("✅" if ok else "❌"))
    lines.append("")
    lines.append("> **时间**：%s" % now)

    # 令牌失效：置顶醒目提示根因
    if guard and guard.get("expired"):
        lines.append("")
        lines.append("> 🔴 **根因：登录令牌已失效**")
        lines.append("> `%s`" % guard.get("msg", ""))
        lines.append("> 请先在 WorkBuddy 客户端重新登录，再重新导出/录入令牌；")
        lines.append("> 否则签到、活跃上报、派猫猫将持续失败并断签。")
        lines.append("")
    elif guard and guard.get("near_expiry"):
        exp_days = guard.get("exp_days")
        lines.append("")
        lines.append("> 🟡 **提醒：登录令牌即将过期**")
        if exp_days is not None:
            lines.append("> 剩余约 %.1f 天，建议尽早重新登录并重导令牌。" % exp_days)
        lines.append("")

    if action == "checked_in":
        lines.append("> **签到**：✅ 签到成功%s" % (("（%s）" % msg) if msg else ""))
    elif action == "skipped":
        lines.append("> **签到**：✅ 今日已签到（幂等，无需重复领取）")
    elif action == "failed" or not ok:
        lines.append("> **签到**：❌ 失败%s" % (("（%s）" % msg) if msg else ""))
    else:
        lines.append("> **签到**：%s" % _s(msg))

    bal = rep.get("total_credits")
    if bal is not None:
        lines.append("> **积分余额**：%s" % bal)
    points = cr.get("points") or rep.get("today_credit")
    if action == "checked_in" and points:
        lines.append("> **本次获得**：+%s" % points)

    streak = rep.get("streak_days")
    if streak is not None:
        wd, wt = rep.get("week_progress_done"), rep.get("week_progress_total")
        extra = ""
        if wd is not None and wt:
            extra = "（本周 %s/%s 天）" % (wd, wt)
        lines.append("> **连续登录**：%s 天%s" % (streak, extra))

    act = rep.get("activity") or {}
    if act.get("status"):
        extra = ""
        if act.get("remaining_days") is not None:
            extra = "，剩 %s 天" % act["remaining_days"]
        lines.append("> **本期活动**：%s · %s%s"
                     % (_s(act.get("activity_name")), _s(act.get("status")), extra))

    # ---- 派猫猫旅行 ----
    lines.append("")
    lines.append("**🐱 派猫猫旅行**")
    tr = rep.get("travel") or {}
    if not tr.get("available"):
        lines.append("- 状态：未获取（查询失败或本次未开启旅行）")
    else:
        st = tr.get("state_text") or "—"
        loc = tr.get("location_name")
        lines.append("- 状态：%s%s" % (st, (" · " + str(loc)) if loc else ""))
        if tr.get("state") == "traveling" and tr.get("remaining_text"):
            lines.append("- 到达倒计时：%s" % tr["remaining_text"])
            if tr.get("reward_credit") is not None:
                lines.append("- 到达后可得：%s 积分" % tr["reward_credit"])
        elif tr.get("state") == "arrived" and tr.get("reward_credit") is not None:
            lines.append("- 可领积分：%s" % tr["reward_credit"])
        if tr.get("energy") is not None:
            lines.append("- 能量余额：%s" % tr["energy"])
        lines.append("- 今日派遣：%s" % ("已达上限，明日再来"
                                    if tr.get("daily_limit_reached") else "尚可派遣"))
        for item in (tr.get("auto_log") or []):
            lines.append("- 动作：%s" % item)

    if not ok:
        lines.append("")
        lines.append("> ⚠️ 签到阶段异常，请查看青龙任务日志。")

    lines.append("")
    lines.append("---")
    lines.append("*由青龙面板定时任务自动执行*")
    return "\n".join(lines)


# --------------------------------------------------------------------------
def main():
    args = sys.argv[1:]
    path = "-"
    for a in args:
        if not a.startswith("--"):
            path = a
            break
    rc = 0
    if "--rc" in args:
        try:
            rc = int(args[args.index("--rc") + 1])
        except Exception:
            rc = 0
    guard = None
    if "--guard" in args:
        try:
            gp = args[args.index("--guard") + 1]
            with open(gp, "r", encoding="utf-8") as f:
                guard = json.loads(f.read())
        except Exception:
            guard = None

    try:
        raw = sys.stdin.read() if path == "-" else open(path, "r", encoding="utf-8").read()
        rep = json.loads(raw) if raw.strip() else {}
    except Exception:
        rep = {}

    cr = rep.get("checkin_result") or {}
    ok = (rc == 0) and (cr.get("action") != "failed") and bool(rep)

    title = build_title(rep, ok, guard)
    desp = build_desp(rep, ok, guard)

    # 控制台留一份人类可读摘要（进青龙日志）
    print("========== 推送内容预览 ==========")
    print("标题: %s" % title)
    print(desp)
    print("==================================")

    key = load_sendkey()
    if not key:
        print("[push] 未找到 Server 酱 sendkey（环境变量 SERVERCHAN_SENDKEY 或同目录 "
              "serverchan.json），跳过推送")
        return 0 if ok else 1

    code, body = send_ftqq(key, title, desp)
    ok_http = code is not None and 200 <= code < 300
    print("[push] Server酱 HTTP %s | %s" % (code, body))
    if not ok_http:
        print("[push] 推送未成功（不影响签到结论）")
    elif '"code":0' not in body.replace(" ", ""):
        print("[push] Server酱 返回异常码（详见上方原文）")

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
