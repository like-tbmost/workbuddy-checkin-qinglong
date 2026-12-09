#!/bin/sh
# ============================================================================
# accessToken 同步部署脚本 —— 对应青龙任务「_WB_at_sync_deploy」
# ----------------------------------------------------------------------------
# 本机把最新 accessToken 导出成 at_payload.json 上传到青龙后，由本脚本把它
# 合并进凭据文件 checkin-rt.json 的 at/at_exp 字段（保留 rt 兜底）。
#
# 用法（青龙定时任务）：
#   sh /ql/data/scripts/workbuddy-checkin-qinglong/at_sync_deploy.sh
#
# 需要设置的环境变量（青龙「环境变量」或任务命令内联）：
#   WORKBUDDY_AT_PAYLOAD  at_payload.json 的绝对路径（本机上传后的落点）
#   WORKBUDDY_RT_FILE     凭据文件路径（可选，默认 ~/.workbuddy/checkin-rt.json）
#
# 整理者：like-tbmost
# ============================================================================
set -e

SKILL_DIR=$(cd "$(dirname "$0")" && pwd)/scripts

if [ -z "$WORKBUDDY_AT_PAYLOAD" ]; then
    echo "[FATAL] 未设置 WORKBUDDY_AT_PAYLOAD（at_payload.json 的绝对路径）"
    exit 1
fi
if [ ! -f "$WORKBUDDY_AT_PAYLOAD" ]; then
    echo "[FATAL] at_payload.json 不存在: $WORKBUDDY_AT_PAYLOAD"
    exit 1
fi

python3 "$SKILL_DIR/at_sync.py"
