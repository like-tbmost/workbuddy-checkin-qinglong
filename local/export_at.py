#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""WorkBuddy accessToken 通用导出 / 同步器（在【本机】运行，配合青龙使用）。

它解决什么问题
----------------------------------------------------------------------------
青龙容器里没有 WorkBuddy 客户端，抓不到令牌。本脚本在你自己的电脑上运行，
从已登录的 WorkBuddy 客户端登录态里解密出 accessToken（at），再推送到你
【自己的】青龙面板，让青龙的签到脚本走 at 直连，绕开 refresh token 轮换失效
（code=12153）。at 是 JWT，签发后约 28 天内有效，每天同步即可滚动续期。

解密能力直接复用仓库自带的 scripts/buddy_station.py（Windows DPAPI /
macOS Keychain / CDP / 进程内存扫描，进程名 workbuddy/codebuddy 自动发现），
因此本脚本只依赖 Python 标准库，无需额外 pip 包，也不含任何解密逻辑副本。

配置（全部走环境变量，绝不硬编码，绝不写死任何人的地址/账号/密码）
----------------------------------------------------------------------------
  QL_URL            青龙面板地址，如 http://192.168.1.10:5700   【自动推送必填】
  QL_USER           青龙账号                                    【自动推送必填】
  QL_PASS           青龙密码                                    【自动推送必填】
  QL_SCRIPTS_DIR    青龙上本仓库 scripts 目录
                    默认 /ql/data/scripts/workbuddy-checkin-qinglong/scripts
  QL_DEPLOY_CRON_NAME  青龙里用于部署 payload 的临时任务名，默认 _WB_at_sync_deploy
  WORKBUDDY_PAYLOAD_OUT 本机生成的 at_payload.json 落点，默认本脚本同目录
  WORKBUDDY_PROCESS_NAMES  可选的客户端进程名补充（逗号分隔），一般无需设置

用法
----------------------------------------------------------------------------
  # 全自动：解密本机 at -> 推送青龙 -> 触发合并（推荐，配计划任务每天跑）
  python3 local/export_at.py

  # 只检查本机令牌有效性（不推送、不写文件，只看剩余天数）
  python3 local/export_at.py --check

  # 只导出 payload 到本地文件，手动上传到青龙（不想把青龙密码交给脚本时用）
  python3 local/export_at.py --payload-only

安全
----------------------------------------------------------------------------
令牌只在内存和你自己的青龙凭据文件中流转；脚本日志不打印令牌明文，
只记录状态与剩余天数。青龙账号密码仅从环境变量读取，不会写入任何文件。
"""
import base64
import ipaddress
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_DIR = os.path.dirname(HERE)
SCRIPTS_DIR_LOCAL = os.path.join(REPO_DIR, "scripts")
if SCRIPTS_DIR_LOCAL not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR_LOCAL)

QL_URL = os.environ.get("QL_URL", "").strip().rstrip("/")
QL_USER = os.environ.get("QL_USER", "")
QL_PASS = os.environ.get("QL_PASS", "")
QL_SCRIPTS_DIR = os.environ.get(
    "QL_SCRIPTS_DIR", "/ql/data/scripts/workbuddy-checkin-qinglong/scripts").rstrip("/")
DEPLOY_CRON_NAME = os.environ.get("QL_DEPLOY_CRON_NAME", "_WB_at_sync_deploy")
PAYLOAD_OUT = os.environ.get("WORKBUDDY_PAYLOAD_OUT") or os.path.join(HERE, "at_payload.json")
LOG_FILE = os.path.join(HERE, "export_at.log")


def log(msg):
    line = "[%s] %s" % (time.strftime("%F %T"), msg)
    print(line)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()
        if len(lines) > 200:
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.writelines(lines[-200:])
    except Exception:
        pass


def load_local_at():
    """复用仓库解密模块，返回 (accessToken, exp_ts, domain)。"""
    import buddy_station as bs
    auth_path = bs.find_login_state()
    if not auth_path:
        raise RuntimeError("未找到本机 WorkBuddy 登录态文件，请先在本机客户端登录")
    token, domain = bs.load_credentials(auth_path)
    seg = token.split(".")[1]
    seg += "=" * (-len(seg) % 4)
    claims = json.loads(base64.urlsafe_b64decode(seg).decode("utf-8", "replace"))
    exp = int(claims["exp"])
    return token, exp, domain


def _is_private_url(url):
    try:
        host = urllib.parse.urlparse(url).hostname or ""
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except Exception:
        return False


def _opener():
    # 私网/本机青龙直连，绕开系统代理，避免代理环境下 401 或连接失败。
    if _is_private_url(QL_URL):
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener()


def ql_api(token, path, data=None, method=None):
    req = urllib.request.Request(QL_URL + path, method=method)
    req.add_header("Authorization", "Bearer " + token)
    req.add_header("Content-Type", "application/json")
    body = json.dumps(data).encode("utf-8") if data is not None else None
    try:
        with _opener().open(req, body, timeout=30) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:
        return -1, str(e)[:200]


def ql_login():
    req = urllib.request.Request(
        QL_URL + "/api/user/login",
        data=json.dumps({"username": QL_USER, "password": QL_PASS}).encode("utf-8"),
        method="POST", headers={"Content-Type": "application/json"})
    with _opener().open(req, timeout=30) as resp:
        d = json.loads(resp.read().decode("utf-8"))
    return d["data"]["token"]


def ensure_deploy_cron(ql_token):
    code, r = ql_api(ql_token, "/api/crons?searchValue=" + DEPLOY_CRON_NAME)
    if code == 200 and isinstance(r, dict) and r.get("data", {}).get("data"):
        return r["data"]["data"][0]["id"]
    code, r = ql_api(ql_token, "/api/crons", {
        "name": DEPLOY_CRON_NAME, "command": "echo init", "schedule": "0 0 1 1 *"}, "POST")
    if code == 200 and isinstance(r, dict) and r.get("code") == 200:
        return r["data"]["id"]
    raise RuntimeError("无法创建部署任务: %s" % str(r)[:120])


def write_payload(at, exp, domain):
    payload = json.dumps({"at": at, "at_exp": exp, "domain": domain}, ensure_ascii=False)
    with open(PAYLOAD_OUT, "w", encoding="utf-8") as f:
        f.write(payload)
    try:
        os.chmod(PAYLOAD_OUT, 0o600)
    except Exception:
        pass
    return payload


def main():
    args = sys.argv[1:]
    try:
        at, exp, domain = load_local_at()
    except Exception as e:
        log("读取本机 accessToken 失败: %s" % str(e)[:200])
        return 1
    days = (exp - time.time()) / 86400.0
    if exp < time.time():
        log("本机 accessToken 已过期，请先在客户端重新登录")
        return 1
    log("本机 accessToken 有效，剩余 %.1f 天" % days)

    if "--check" in args:
        log("检查模式：不推送、不写文件")
        return 0

    payload = write_payload(at, exp, domain)
    log("已生成本地 payload: %s" % PAYLOAD_OUT)

    if "--payload-only" in args:
        log("仅导出模式：请把该文件上传到你自己的青龙，再运行青龙端 at_sync_deploy.sh")
        return 0

    # ---- 自动推送到使用者自己的青龙 ----
    if not (QL_URL and QL_USER and QL_PASS):
        log("自动推送缺少 QL_URL / QL_USER / QL_PASS 环境变量（或用 --payload-only 手动导出）")
        return 1
    try:
        ql_token = ql_login()
    except Exception as e:
        log("青龙登录失败: %s" % str(e)[:200])
        return 1
    log("青龙登录成功")

    # 1) 上传 payload 到青龙脚本仓库
    code, r = ql_api(ql_token, "/api/scripts", {
        "filename": "at_payload.json", "path": "at_payload.json", "content": payload}, "POST")
    if code != 200 or (isinstance(r, dict) and r.get("code") != 200):
        log("上传 payload 失败: %s" % str(r)[:150])
        return 1

    # 2) 部署任务：cp payload 到仓库 scripts 目录并运行 at_sync.py
    try:
        tid = ensure_deploy_cron(ql_token)
    except Exception as e:
        log("准备部署任务失败: %s" % str(e)[:150])
        return 1
    cmd = ("cp -f /ql/data/scripts/at_payload.json/at_payload.json %s/at_payload.json && "
           "python3 %s/at_sync.py" % (QL_SCRIPTS_DIR, QL_SCRIPTS_DIR))
    ql_api(ql_token, "/api/crons", {
        "id": tid, "name": DEPLOY_CRON_NAME, "command": cmd, "schedule": "0 0 1 1 *"}, "PUT")
    code, r = ql_api(ql_token, "/api/crons/run", [tid], "PUT")
    if code != 200:
        log("触发同步失败: %s" % str(r)[:150])
        return 1

    # 3) 等待并读取部署结果（只摘要，不含令牌）
    time.sleep(4)
    code, r = ql_api(ql_token, "/api/crons/%s/log" % tid)
    if code == 200 and isinstance(r, dict):
        log_text = r.get("data", "")
        if '"ok": true' in log_text or '"ok":true' in log_text:
            log("青龙凭据同步成功")
            return 0
        log("青龙同步结果: %s" % log_text[-300:].replace("\n", " "))
        return 1
    log("读取同步日志失败")
    return 1


if __name__ == "__main__":
    sys.exit(main())
