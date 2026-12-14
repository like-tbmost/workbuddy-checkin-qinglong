# WorkBuddy 加油站签到 · 青龙面板版

> WorkBuddy「Buddy 加油站」**每日签到 + 派猫猫旅行 + 活跃上报**的青龙面板定时任务集合。
> 由 **[@like-tbmost](https://github.com/like-tbmost)** 整理，专注青龙部署与分享。

一套包含：**青龙端签到任务** + **本机 token 自动同步工具**。照着本文「快速开始」做一遍即可每天自动签到。

---

## ⚠️ 先看这三句（新手必读）

1. **青龙容器里抓不到 token**。青龙一般跑在服务器 / NAS / Docker 上，没有 WorkBuddy 桌面客户端；令牌的解密密钥只驻留在客户端进程内存里。所以「抓 token」必须在你**装了客户端的本机**做，再推给青龙。
2. **不需要把 WorkBuddy 账号密码交给任何脚本**。令牌只在你本机和**你自己的**青龙之间流转，脚本不打印令牌明文。
3. **令牌等同账号钥匙**。`refresh_token` / `accessToken` 泄露会被盗号，填好的凭据文件不要外传、不要提交到 Git。

---

## 一、这套方案怎么工作（30 秒看懂）

```mermaid
graph LR
    A["本机 WorkBuddy 客户端<br/>（已登录）"] -->|"export_at.py 解密"| B["at_payload.json"]
    B -->|"推送到你自己的青龙"| C["青龙凭据文件<br/>checkin-rt.json"]
    C --> D["签到主任务<br/>签到 + 旅行 + 活跃"]
    D --> E["结果推送 Server 酱"]
```

三个角色各司其职：

| 角色 | 在哪运行 | 作用 |
| --- | --- | --- |
| `local/export_at.py` | **你的本机**（Windows / macOS / Linux） | 解密客户端登录态取出 accessToken，推送到你的青龙 |
| `_WB_at_sync_deploy` | 青龙（由本机工具自动创建维护） | 把收到的 at 合并进凭据文件 |
| `checkin.sh` 签到主任务 | 青龙 | 每天用 at 直连执行签到 / 旅行 / 活跃上报 |

每天定时执行四件事（顺序固定）：

| 步骤 | 动作 | 接口 |
| --- | --- | --- |
| 1 | 签到 | `POST /v2/billing/meter/daily-checkin`（幂等，重复跑不会重复领） |
| 2 | 旅行·领取 | `POST /activity/growth/buddy/travel/claim`（猫猫到达后领取积分） |
| 3 | 旅行·派出 | `POST /activity/growth/buddy/travel/depart`（每天有新派遣机会时派出） |
| 4 | 活跃上报 | `POST /v2/report`（`chat_request_send` 事件，点亮「连续登录」日历） |

另有一个**令牌守卫**前置闸门：每天先自检登录令牌，失效或临期时推送一条明确可操作的告警，帮你第一时间发现断签根因。

---

## 二、快速开始：照着做（核心）

### 第 0 步：准备三样东西

- ✅ 一个能登录的**青龙面板**（记好地址、账号、密码）
- ✅ 本机装了 **WorkBuddy 桌面客户端并已登录**（签到账号就是这个客户端的账号）
- ✅ 本机有 **Python 3.8+**（`python3 --version` 或 Windows 上 `py -3 --version` 能出版本号即可，无需 pip 装包）

### 第 1 步：青龙导入脚本仓库

青龙面板 → **脚本管理 → 新建仓库**，填本仓库地址：

```
https://github.com/like-tbmost/workbuddy-checkin-qinglong.git
```

导入后目录应为 `/ql/data/scripts/workbuddy-checkin-qinglong/`（若青龙给的目录名不同，记住实际路径，后面要用）：

```
/ql/data/scripts/workbuddy-checkin-qinglong/
├── README.md
├── checkin.sh                        # 签到主任务的青龙命令入口
├── at_sync_deploy.sh                 # at 同步任务的青龙命令入口（手动导出方式才用）
├── config/
│   ├── checkin-rt.example.json       # 长效令牌凭据占位示例
│   ├── at_payload.example.json       # accessToken 上传占位示例
│   └── serverchan.example.json       # Server 酱 sendkey 占位示例
├── local/                            # 【本机运行】accessToken 自动导出/同步工具
│   ├── export_at.py                  # 解密本机 at 并推送到你的青龙
│   └── .env.example                  # 青龙地址/账号/密码等变量占位示例
└── scripts/
    ├── wbd_score_daily.sh            # 签到主流程（自身目录定位）
    ├── buddy_station.py              # 签到/旅行核心技能（含解密）
    ├── wbd_token_guard.py            # 令牌自检守卫
    ├── wbd_activity_report.py        # 活跃上报
    ├── wbd_push.py                   # Server 酱推送
    ├── at_sync.py                    # accessToken 合并器
    ├── rt_auth.py                    # 长效令牌通道
    ├── web_auth.py                   # 网页授权通道
    ├── push_notify.py                # 多渠道推送
    └── push_message.py               # 推送底层实现
```

脚本一律以**自身所在目录**为根目录，放在任意子目录都能运行。

### 第 2 步：青龙配推送（可选但推荐）

青龙面板 → **环境变量**，新增：

| 名称 | 值 | 说明 |
| --- | --- | --- |
| `SERVERCHAN_SENDKEY` | 你的 Server 酱 Turbo sendkey | 推送签到结果和令牌告警；不填也能签到，只是没推送 |

### 第 3 步：青龙建「签到主任务」

青龙面板 → **定时任务 → 新建任务**：

- **名称**：`WorkBuddy加油站 签到+派猫猫旅行`
- **命令**（路径按你第 1 步的实际目录调整）：
  ```sh
  sh /ql/data/scripts/workbuddy-checkin-qinglong/checkin.sh
  ```
- **定时规则**：`0 30 9 * * *`（每天 09:30）

> 这时先**不要**手动运行它——还没有令牌，会报凭据缺失。先把第 4、5 步做完再回来跑。

> **不用**手动建 at 同步任务。第 5 步的本机工具会自动创建并维护名为 `_WB_at_sync_deploy` 的青龙任务。

### 第 4 步：本机配置你自己的青龙信息

把仓库克隆（或下载）到本机，进入 `local/` 目录，把 `.env.example` 复制为 `.env` 并填入**你自己的**信息：

```sh
git clone https://github.com/like-tbmost/workbuddy-checkin-qinglong.git
cd workbuddy-checkin-qinglong/local
cp .env.example .env
```

编辑 `.env`：

```ini
QL_URL=http://192.168.1.10:5700          # 你的青龙地址
QL_USER=your_qinglong_username           # 你的青龙账号
QL_PASS=your_qinglong_password           # 你的青龙密码
QL_SCRIPTS_DIR=/ql/data/scripts/workbuddy-checkin-qinglong/scripts
```

| 变量 | 是否必填 | 说明 |
| --- | --- | --- |
| `QL_URL` | 自动推送必填 | 你的青龙地址，如 `http://192.168.1.10:5700` |
| `QL_USER` | 自动推送必填 | 你的青龙账号 |
| `QL_PASS` | 自动推送必填 | 你的青龙密码 |
| `QL_SCRIPTS_DIR` | 否 | 青龙上本仓库 `scripts` 目录，默认 `/ql/data/scripts/workbuddy-checkin-qinglong/scripts`；目录名不同就改这里 |
| `QL_DEPLOY_CRON_NAME` | 否 | 部署用临时任务名，默认 `_WB_at_sync_deploy` |
| `WORKBUDDY_PAYLOAD_OUT` | 否 | 本机 payload 落点，默认脚本同目录 |

> 青龙账号密码只从环境变量读取，脚本不写入任何文件。`.env` 已被 `.gitignore` 屏蔽，不会上传。
> 若不想把青龙密码写进文件，也可设成系统环境变量，效果一样。

### 第 5 步：本机验证并跑一次

确认 WorkBuddy 客户端**处于登录状态**，在仓库根目录执行：

```bash
# 先检查：只看令牌剩余天数，不推送、不写文件
python3 local/export_at.py --check

# 看到「accessToken 有效，剩余 xx 天」后，正式全自动推送
python3 local/export_at.py
```

Windows 若 `python3` 不可用，换成 `py -3` 或 `python`。

全自动模式会：解密本机 at → 上传 payload → 自动建/更新青龙的 `_WB_at_sync_deploy` 任务 → 触发合并。日志 `local/export_at.log` 只记录状态和剩余天数，不含令牌明文。

看到 `青龙凭据同步成功` 就说明令牌已经进青龙了。

### 第 6 步：本机设为每天定时

at 有效期约 28 天，建议每天同步一次（滚动续期）。

- **Windows · 任务计划程序**：新建基本任务，每天触发，操作「启动程序」：
  - 程序：你的 `python.exe` 路径
  - 参数：`C:\path\to\workbuddy-checkin-qinglong\local\export_at.py`
  - 起始目录：`C:\path\to\workbuddy-checkin-qinglong`
  - 环境变量用系统环境变量配置 `QL_URL` / `QL_USER` / `QL_PASS`（脚本同目录的 `.env` 也可被读取）
- **Linux / macOS · cron**：
  ```sh
  15 9 * * * cd /path/to/workbuddy-checkin-qinglong && \
    python3 local/export_at.py >> local/export_at.log 2>&1
  ```
  （变量写在 `.env` 里即可，不必挂在命令行）

### 第 7 步：回青龙手动跑一次签到，验收

回到青龙，手动运行一次第 3 步建的签到主任务，日志里应看到：

```
[env] 解释器: python3 ...
---------- GUARD ----------
[guard] 令牌守卫退出码: 0
---------- RUN ----------
[run] 技能退出码: 0
---------- ACTIVITY ----------
---------- PUSH ----------
[RESULT] 签到成功
```

**验收清单**：

- [ ] 第 5 步 `--check` 显示令牌有效、剩余约 28 天
- [ ] 第 5 步全自动推送显示「青龙凭据同步成功」
- [ ] 第 7 步签到日志 `[RESULT] 签到成功`、守卫退出码 0
- [ ] （配了 Server 酱）手机收到推送

以上全绿，之后每天 09:15 本机推令牌 + 09:30 青龙签到，全自动运行。

---

## 三、令牌通道说明（遇到问题时再看）

签到接口需要一个有效的 **accessToken（at）**。本项目支持三条通道，**按「快速开始」做时会自动使用通道 C+**，下面只是原理说明：

### 通道 C：长效令牌

在 `checkin-rt.json` 里填 `refresh_token`（字段 `rt`），脚本用它换 at 并自动续期。

```json
{ "rt": "YOUR_REFRESH_TOKEN_HERE" }
```

获取：`scripts/rt_auth.py --export-rt --save` 从已登录客户端导出。

### 通道 C+：缓存 accessToken（本方案默认）

refresh token 是**轮换式**的——客户端每次后台刷新都会作废旧 token，导致青龙里的旧 rt 报 `code=12153`。改用缓存 at 直连可彻底绕开：

```json
{
  "rt": "YOUR_REFRESH_TOKEN_HERE",
  "at": "YOUR_ACCESS_TOKEN_HERE",
  "at_exp": 1900000000,
  "v": 1
}
```

`local/export_at.py` 每天把最新 at 合并进来，就是这条通道。

### 通道 B：网页授权（无本地登录态场景）

`scripts/web_auth.py --setup-code` 等命令，把浏览器授权码录入 `~/.workbuddy/checkin-cred.json`。详见 `python3 scripts/web_auth.py --help`。

---

## 四、at 同步任务细节

本机工具已自动完成上传与合并，本节供手动方式参考。

1. 本机解密客户端登录态导出 `at_payload.json` 并上传到青龙；
2. 青龙任务设环境变量 `WORKBUDDY_AT_PAYLOAD` 指向该文件；
3. 运行 `at_sync_deploy.sh`，它调用 `at_sync.py` 把 `at`/`at_exp` 合并进 `checkin-rt.json`（保留 rt 兜底，绝不打印令牌）。

payload 格式见 `config/at_payload.example.json`：

```json
{
  "at": "YOUR_ACCESS_TOKEN_HERE",
  "at_exp": 1900000000,
  "domain": "https://copilot.tencent.com"
}
```

合并结果只输出状态摘要（是否成功、剩余天数、是否还有 rt），不含令牌明文。

---

## 五、本机工具高级用法

在WorkBuddy 客户端保持登录的前提下：

```bash
# 全自动：解密 at -> 推送你的青龙 -> 触发合并（推荐）
python3 local/export_at.py

# 只检查本机令牌有效性（不推送、不写文件）
python3 local/export_at.py --check

# 只导出 payload 到本地，手动上传到青龙
# （不想把青龙密码交给脚本时用，配合第四章手动流程）
python3 local/export_at.py --payload-only
```

解密直接复用仓库自带的 `scripts/buddy_station.py`（Windows DPAPI / macOS Keychain / CDP / 进程内存扫描，`workbuddy` / `codebuddy` 进程名自动发现），客户端升级改进程名也能自动识别。

青龙端其他环境变量：

| 变量 | 是否必填 | 说明 |
| --- | --- | --- |
| `WORKBUDDY_RT_FILE` | 否 | 凭据文件路径，默认 `~/.workbuddy/checkin-rt.json` |
| `WORKBUDDY_AT_PAYLOAD` | 仅手动 at 同步必填 | 本机上传的 `at_payload.json` 绝对路径 |
| `WORKBUDDY_SCORE_PUSH_CONFIG` | 否 | 多渠道推送配置路径，默认 `~/.workbuddy/workbuddy-push-message/config.json` |

---

## 六、常见问题 FAQ

**Q1：签到报 `code=12153 refresh token revoked`？**
refresh token 被客户端后台刷新轮换作废了。按「快速开始」用 `local/export_at.py` 走通道 C+ 缓存 at 直连即可绕开。

**Q2：`--check` 报「未找到本机 WorkBuddy 登录态文件」？**
本机没登录 WorkBuddy 客户端，或客户端版本较新换了登录态路径。先在客户端登录一次；仍找不到可在 `.env` 加 `WORKBUDDY_PROCESS_NAMES=workbuddy.exe,workbuddy-app.exe`（一般无需，已自动发现）。

**Q3：`--check` 报「accessToken 已过期」？**
在客户端重新登录一次，再跑同步。

**Q4：全自动推送报「青龙登录失败」？**
核对 `.env` 里 `QL_URL` / `QL_USER` / `QL_PASS`；确认本机浏览器能打开青龙地址；地址别带多余斜杠。

**Q5：推送显示「上传 payload 失败」或同步结果 `ok:false`？**
核对 `QL_SCRIPTS_DIR` 是否等于你青龙上的实际 scripts 目录路径。青龙仓库目录名可能不是 `workbuddy-checkin-qinglong`，按实际改。

**Q6：Server 酱没收到推送？**
确认青龙环境变量 `SERVERCHAN_SENDKEY` 已填且有效；当日发送条数可能超限（测试时多次触发容易撞限额），次日恢复。

**Q7：能不能完全不装本机工具？**
可以，但要手动维护令牌（见第三章通道 B/C），且 refresh token 通道容易 12153 失效。想要稳定自动，建议按本文用本机工具。

---

## 📄 版权归属说明

- 本仓库的签到、旅行、活跃上报等核心脚本源自 WorkBuddy 官方签到技能与社区实现，原作者/版权归相应权利人所有。
- 本仓库由 **[@like-tbmost](https://github.com/like-tbmost)** 整理，仅做**青龙部署适配、凭据环境变量化、路径改造与文档补充**，并将源码中的作者/项目标识替换为整理者信息；原源码著作权仍归原权利人。
- 本仓库为个人使用整理分享，不含任何官方商标授权；如有侵权请联系删除。
- 使用本仓库产生的账号风险（令牌泄露、签到异常等）由使用者自行承担。
