#!/bin/sh
# WorkBuddy 加油站签到 —— 青龙定时任务入口（薄封装）
# 用法：sh /ql/data/scripts/workbuddy-checkin-qinglong/checkin.sh
# 整理者：like-tbmost
BASE_DIR=$(cd "$(dirname "$0")" && pwd)
exec sh "$BASE_DIR/scripts/wbd_score_daily.sh" "$@"
