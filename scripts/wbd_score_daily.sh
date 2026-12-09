#!/bin/sh
# ============================================================================
# WorkBuddy「Buddy 加油站」每日签到 + 派猫猫旅行  —— 青龙面板定时任务
# ----------------------------------------------------------------------------
# 一次跑完三件事，顺序固定「先领后派、再补活跃」：
#   1) 签到        POST /v2/billing/meter/daily-checkin        （幂等）
#   2) 旅行·领取    POST /activity/growth/buddy/travel/claim    （仅 state=arrived 时）
#   3) 旅行·派出    POST /activity/growth/buddy/travel/depart   （仅 daily_limit_reached=false 时）
#   4) 活跃上报    POST /v2/report  (chat_request_send)         （点亮「连续登录」日历）
#
#   说明：客户端「连续登录/活跃记录」日历打勾，依赖「当日完成一次对话」行为；
#   仅签到接口不触发该记录，故新增第 4 步「活跃上报」，用官方 report 通道
#   发送 chat_request_send 事件（必须携带 userId，否则被静默丢弃）。
#
# 结果推送：签到 + 旅行 + 活跃上报的完整结果经 wbd_push.py 推送到 Server 酱。
# 失败隔离：活跃上报为独立阶段，失败不影响签到结论；退出码只反映「签到」结论。
# 令牌守卫：每日先跑 wbd_token_guard.py 自检登录令牌，一旦「已失效/临期」会
#           立即推送**明确可操作**的告警（而非笼统的「签到失败」），并把结果
#           传给 wbd_push.py 让推送正文点明根因。
#
# 凭据：全部走环境变量 / 本地文件，本脚本与仓库均不含任何令牌，也不打印令牌。
#       详见 README「凭据配置」章节（WORKBUDDY_RT_FILE / SERVERCHAN_SENDKEY 等）。
# 整理者：like-tbmost（原项目 WorkBuddy 签到技能，版权归属见 README）
# ============================================================================

# --- 以脚本自身所在目录为根目录，放到任意子目录都能运行 -------------------
SKILL_DIR=$(cd "$(dirname "$0")" && pwd)

# --- 动态取解释器（不写死版本号）--------------------------------------------
PY=""
for cand in python3 python; do
    p=$(command -v "$cand" 2>/dev/null) || continue
    [ -n "$p" ] && PY="$p" && break
done
if [ -z "$PY" ]; then
    echo "[FATAL] PATH 中找不到 python3 / python 解释器"
    exit 1
fi
echo "[env] 解释器: $PY ($("$PY" -V 2>&1))"
echo "[env] 时间  : $(date '+%F %T %Z')"

if [ ! -d "$SKILL_DIR" ]; then
    echo "[FATAL] 技能目录不存在: $SKILL_DIR"
    exit 1
fi
cd "$SKILL_DIR" || exit 1

J=$(mktemp 2>/dev/null || echo "/tmp/_wbd_result.json")
E=$(mktemp 2>/dev/null || echo "/tmp/_wbd_err.txt")
G=$(mktemp 2>/dev/null || echo "/tmp/_wbd_guard.json")

# --- 令牌守卫：自检登录令牌（已失效/临期时立即推送明确告警）----------------
echo "---------- GUARD ----------"
"$PY" "$SKILL_DIR/wbd_token_guard.py" --json --warn-days 3 >"$G" 2>&1
GRC=$?
echo "[guard] 令牌守卫退出码: $GRC"
if [ -s "$G" ]; then
    cat "$G"
fi
# 令牌已失效（退出码 1）时，签到/活跃上报/旅行必然失败，仍继续跑完以留存日志，
# 但推送阶段会用 guard 结果点明根因。

# --- 签到 + 旅行闭环（技能内部：先领后派；旅行失败不影响签到结论）----------
echo "---------- RUN ----------"
"$PY" buddy_station.py checkin --travel-auto --json --no-toast --no-push >"$J" 2>"$E"
RC=$?
[ -s "$E" ] && cat "$E"
echo "[run] 技能退出码: $RC"

# --- 活跃上报：点亮「连续登录 / 活跃记录」日历（失败不影响签到结论）------
echo "---------- ACTIVITY ----------"
A=$(mktemp 2>/dev/null || echo "/tmp/_wbd_activity.json")
"$PY" "$SKILL_DIR/wbd_activity_report.py" --json --no-push >"$A" 2>&1
ARC=$?
echo "[activity] 活跃上报退出码: $ARC"
if [ -s "$A" ]; then
    cat "$A"
fi

# --- 推送签到 + 旅行结果（推送失败不影响签到结论；传入 guard 点明根因）----
echo "---------- PUSH ----------"
"$PY" "$SKILL_DIR/wbd_push.py" "$J" --rc "$RC" --guard "$G"
FRC=$?
rm -f "$J" "$E" "$A" "$G"
echo "---------- END ----------"

# --- 结论：只以「签到」为准 --------------------------------------------------
if [ "$FRC" -eq 0 ]; then
    echo "[RESULT] 签到成功（旅行与活跃上报阶段无论成败，均不影响本结论）"
    exit 0
fi
echo "[RESULT] 签到失败（技能退出码 $RC）"
exit 1
