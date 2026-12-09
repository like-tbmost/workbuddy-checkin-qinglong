#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""accessToken 同步器：把 at_payload.json 里的 at/at_exp 合并进 checkin-rt.json。

本机定时任务每天导出最新 accessToken 上传到青龙后，调用本脚本完成凭据更新。
只改 at/at_exp 两个字段，保留 rt 作为兜底，绝不打印令牌明文。
"""
import json, os, stat, sys, time

HOME = os.path.expanduser("~")
DIR = os.path.join(HOME, ".workbuddy")
# 凭据文件路径可用环境变量覆盖（分享版：避免改代码）
RT_FILE = os.environ.get("WORKBUDDY_RT_FILE") or os.path.join(DIR, "checkin-rt.json")
DIR = os.path.dirname(RT_FILE)
# payload 由本机上传；可用 WORKBUDDY_AT_PAYLOAD 覆盖，默认放技能 scripts 目录
HERE = os.path.dirname(os.path.abspath(__file__))
PAYLOAD = os.environ.get("WORKBUDDY_AT_PAYLOAD") or os.path.join(HERE, "at_payload.json")


def main():
    try:
        with open(PAYLOAD, "r", encoding="utf-8") as f:
            p = json.load(f)
        at = str(p.get("at") or "").strip()
        at_exp = p.get("at_exp")
    except Exception as e:
        print(json.dumps({"ok": False, "msg": "读取payload失败: %s" % str(e)[:120]}, ensure_ascii=False))
        return 1

    if not at or not isinstance(at_exp, (int, float)):
        print(json.dumps({"ok": False, "msg": "payload缺少at/at_exp"}, ensure_ascii=False))
        return 1
    if at_exp < time.time():
        print(json.dumps({"ok": False, "msg": "at已过期(at_exp in past)"}, ensure_ascii=False))
        return 1

    os.makedirs(DIR, exist_ok=True)
    obj = {}
    try:
        if os.path.isfile(RT_FILE):
            with open(RT_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                obj = loaded
    except Exception:
        pass

    obj["at"] = at
    obj["at_exp"] = int(at_exp)
    obj["at_synced_at"] = int(time.time())
    if p.get("domain"):
        obj["at_domain"] = p["domain"]
    obj.setdefault("v", 1)

    with open(RT_FILE, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(RT_FILE, stat.S_IRUSR | stat.S_IWUSR)
    except Exception:
        pass

    print(json.dumps({
        "ok": True,
        "action": "at_synced",
        "exp_days": round((at_exp - time.time()) / 86400.0, 1),
        "has_rt": bool(obj.get("rt")),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
