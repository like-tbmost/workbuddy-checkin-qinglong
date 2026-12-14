# WorkBuddy 加油站签到 · 青龙面板版

> WorkBuddy「Buddy 加油站」**每日签到 + 派猫猫旅行 + 活跃上报**的青龙面板定时任务集合。
> 由 **[@like-tbmost](https://github.com/like-tbmost)** 整理，专注青龙部署与分享。
>
> 本仓库包含两个任务：
> 1. **签到主任务** —— 对应青龙任务 `WorkBuddy加油站 签到+派猫猫旅行`
> 2. **accessToken 同步任务** —— 对应青龙任务 `_WB_at_sync_deploy`（可选，用于绕开 refresh token 轮换冲突）

---

## ⚠️ 安全说明（务必先读）

- 本仓库**不含任何令牌、账号、密码**。所有敏感信息都以**环境变量**或**本地凭据文件**提供，脚本只读取、从不打印。
- `config/` 目录下的 `*.example.json` 只是**占位示例**，值为 `YOUR_xxx_HERE`，需复制改名后填入自己的真实值。
- **令牌等同账号钥匙**：`refresh_token` / `accessToken` 泄露会导致账号被盗用，请勿把填好的凭据文件上传到任何地方。
- 凭据文件建议 `0600` 权限；已通过 `.gitignore` 屏蔽，正常情况下不会被 git 追踪。

---

## 一、它是做什么的

每天定时执行四件事（顺序固定）：

| 步骤 | 动作 | 接口 |
| --- | --- | --- |
| 1 | 签到 | `POST /v2/billing/meter/daily-checkin`（幂等，重复跑不会重复领） |
| 2 | 旅行·领取 | `POST /activity/growth/buddy/travel/claim`（猫猫到达后领取积分） |
| 3 | 旅行·派出 | `POST /activity/growth/buddy/travel/depart`（每天有新派遣机会时派出） |
| 4 | 活跃上报 | `POST /v2/report`（`chat_request_send` 事件，点亮「连续登录」日历） |

此外还有一个**令牌守卫**前置闸门：每天先自检登录令牌，若已失效或临期，推送一条**明确可操作**的告警（而不是笼统的「签到失败」），帮你第一时间发现断签根因。

结果（签到 + 旅行 + 活跃上报）统一推送到 **Server 酱（ServerChan Turbo）**。

---

## 二、青龙面板部署

### 1. 导入脚本

青龙面板 → **脚本管理 → 新建仓库**，填入本仓库地址；或在脚本目录新建文件夹并上传全部文件。

假设导入后目录为 `/ql/data/scripts/workbuddy-checkin-qinglong/`：

```
/ql/data/scripts/workbuddy-checkin-qinglong/
├── README.md
├── checkin.sh                        # 签到主任务的青龙命令入口
├── at_sync_deploy.sh                 # at 同步任务的青龙命令入口（可选）
├── config/
│   ├── checkin-rt.example.json       # 长效令牌凭据占位示例
│   ├── at_payload.example.json       # accessToken 上传占位示例
│   └── serverchan.example.json       # Server 酱 sendkey 占位示例
├── local/                            # 【本机运行】accessToken 自动导出/同步工具
│   ├── export_at.py                  # 解密本机 at 并推送到你的青龙
│   └── .env.example                  # 青龙地址/账号/密码等变量占位示例
└── scripts/
    ├── wbd_score_daily.sh            # 签到主流程（自身目录定位）
    ├── buddy_station.py              # 签到/旅行核心技能
    ├── wbd_token_guard.py            # 令牌自检守卫
    ├── wbd_activity_report.py        # 活跃上报
    ├── wbd_push.py                   # Server 酱推送
    ├── at_sync.py                    # accessToken 合并器
    ├── rt_auth.py                    # 长效令牌通道（通道 C）
    ├── web_auth.py                   # 网页授权通道（通道 B）
    ├── push_notify.py                # 多渠道推送
    └── push_message.py               # 推送底层实现
```

脚本一律以**自身所在目录**为根目录，放在任意子目录都能运行。

### 2. 配置凭据（环境变量 + 占位符）

本项目**不使用硬编码凭据**，全部通过环境变量或本地文件提供。推荐用青龙的「环境变量」配置（避免在文件里写明文）：

| 环境变量 | 是否必填 | 说明 |
| --- | --- | --- |
| `WORKBUDDY_RT_FILE` | 否 | 凭据文件路径，默认 `~/.workbuddy/checkin-rt.json`。若你用青龙环境变量注入令牌，可指向自定义路径 |
| `WORKBUDDY_AT_PAYLOAD` | 仅 at 同步任务必填 | 本机上传的 `at_payload.json` 绝对路径 |
| `SERVERCHAN_SENDKEY` | 推荐 | Server 酱 Turbo 的 sendkey（推送结果和告警用） |
| `WORKBUDDY_SCORE_PUSH_CONFIG` | 否 | 多渠道推送配置路径，默认 `~/.workbuddy/workbuddy-push-message/config.json` |

**凭据文件**（二选一）：

- **方式 A（推荐，环境变量）**：在青龙「环境变量」里添加各项，脚本优先读环境变量。
- **方式 B（本地文件）**：复制占位示例并填入真实值：
  ```sh
  cd /ql/data/scripts/workbuddy-checkin-qinglong/config
  cp checkin-rt.example.json ~/.workbuddy/checkin-rt.json
  # 编辑 ~/.workbuddy/checkin-rt.json，把 YOUR_xxx_HERE 换成自己的令牌
  chmod 600 ~/.workbuddy/checkin-rt.json
  ```
  `checkin-rt.json` 字段说明见下方「三、令牌从哪来」。

> Server 酱 sendkey 也可放同目录 `serverchan.json`（见 `config/serverchan.example.json`），但青龙里更推荐用 `SERVERCHAN_SENDKEY` 环境变量。

### 3. 新建定时任务

青龙面板 → **定时任务 → 新建任务**：

**任务一：签到主任务**
- **名称**：`WorkBuddy加油站 签到+派猫猫旅行`
- **命令**：
  ```sh
  sh /ql/data/scripts/workbuddy-checkin-qinglong/checkin.sh
  ```
- **定时规则**：`0 30 9 * * *`（每天 09:30）

**任务二：accessToken 同步（可选，见「四、at 同步任务」）**
- **名称**：`_WB_at_sync_deploy`
- **命令**：
  ```sh
  sh /ql/data/scripts/workbuddy-checkin-qinglong/at_sync_deploy.sh
  ```
- **定时规则**：手动触发型（如 `0 0 1 1 *`），由本机推送新 at 后再运行

先手动运行一次任务一，日志里应看到：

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

---

## 三、令牌从哪来（关键）

签到接口需要一个有效的 **accessToken（at）**。本项目支持三条通道，任选其一即可：

### 通道 C：长效令牌（推荐，最省心）

在 `checkin-rt.json` 里填 `refresh_token`（字段 `rt`）。脚本会用它向官方网关换取 accessToken，并自动续期，长期不依赖客户端登录状态。

```json
{
  "rt": "YOUR_REFRESH_TOKEN_HERE"
}
```

获取方式：本机运行过签到技能时，用 `scripts/rt_auth.py --export-rt --save` 从已登录的客户端导出；或在客户端登录态里找到 refresh token 后手动填入。

### 通道 C+：缓存 accessToken（推荐，绕开轮换冲突）

refresh token 是**轮换式**的——客户端每次后台刷新都会作废旧 token，导致青龙里的旧 rt 报 `code=12153`。若你遇到这个错误，改用缓存 at 直连：

- `checkin-rt.json` 里同时填 `at` 和 `at_exp`（Unix 秒级时间戳）；
- 脚本优先用未过期的 at 直连，彻底绕开 refresh token 轮换；
- at 有效期约 28 天，过期前用「四、at 同步任务」更新即可。

```json
{
  "rt": "YOUR_REFRESH_TOKEN_HERE",
  "at": "YOUR_ACCESS_TOKEN_HERE",
  "at_exp": 1900000000,
  "v": 1
}
```

### 通道 B：网页授权（macOS 等无本地登录态场景）

用 `scripts/web_auth.py --setup-code` 等命令，把浏览器里生成的授权码录入到 `~/.workbuddy/checkin-cred.json`。详见 `python3 scripts/web_auth.py --help`。

---

## 四、at 同步任务（可选，绕开 refresh token 轮换）

当 refresh token 因客户端重登而轮换失效时，用本任务把本机导出的最新 accessToken 推送到青龙并合并进凭据文件。

**工作流**：
1. 本机定时解密客户端登录态，导出最新 at 成 `at_payload.json` 并上传到青龙——推荐直接用「五、本机自动同步 token」的 `local/export_at.py` 全自动完成（它会自动上传并触发下方合并任务）；
2. 青龙任务设置环境变量 `WORKBUDDY_AT_PAYLOAD` 指向该文件；
3. 运行 `at_sync_deploy.sh`，它会调用 `at_sync.py` 把 `at`/`at_exp` 合并进 `checkin-rt.json`（保留 rt 兜底，绝不打印令牌）。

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

## 五、本机自动同步 token（推荐，最接近全自动体验）

### 为什么青龙面板不能自己抓 token

青龙一般跑在服务器 / NAS / Docker 里，上面**没有 WorkBuddy 桌面客户端**。而 accessToken 藏在
「运行中的客户端登录态」里——5.6.2+ 起加密密钥（`atRestSecretKey`）只驻留在客户端进程内存中，
必须在**装了客户端的本机**上才能解出来。所以抓 token 这一步只能在本机做，再推给你的青龙。

`local/export_at.py` 就是干这件事的：它在本机解密出 at，通过青龙 API 推送到你自己的面板，
再触发青龙端的合并任务。解密直接复用仓库自带的 `scripts/buddy_station.py`（支持 Windows
DPAPI / macOS Keychain / CDP / 进程内存扫描，`workbuddy` / `codebuddy` 进程名自动发现）。

### 1. 配置你自己的青龙信息

复制 `local/.env.example` 为 `.env` 并填入**你自己的**信息，或直接设成系统环境变量：

| 变量 | 是否必填 | 说明 |
| --- | --- | --- |
| `QL_URL` | 自动推送必填 | 你的青龙地址，如 `http://192.168.1.10:5700` |
| `QL_USER` | 自动推送必填 | 你的青龙账号 |
| `QL_PASS` | 自动推送必填 | 你的青龙密码 |
| `QL_SCRIPTS_DIR` | 否 | 青龙上本仓库 `scripts` 目录，默认 `/ql/data/scripts/workbuddy-checkin-qinglong/scripts` |
| `QL_DEPLOY_CRON_NAME` | 否 | 部署用临时任务名，默认 `_WB_at_sync_deploy` |
| `WORKBUDDY_PAYLOAD_OUT` | 否 | 本机 payload 落点，默认脚本同目录 |

> 青龙账号密码只从环境变量读取，脚本不写入任何文件、不打印令牌明文。`.env` 已被 `.gitignore` 屏蔽。

### 2. 三种运行方式

在本机客户端**保持登录**的状态下：

```bash
# 全自动：解密 at -> 推送你的青龙 -> 触发合并（推荐）
python3 local/export_at.py

# 只检查本机令牌有效性（不推送、不写文件，先看剩余天数）
python3 local/export_at.py --check

# 只导出 payload 到本地，手动上传到青龙（不想把青龙密码交给脚本时用）
python3 local/export_at.py --payload-only
```

Windows 若 `python3` 不可用，换成 `py -3` 或 `python`。

### 3. 设为每天定时运行

at 有效期约 28 天，建议每天同步一次（滚动续期）。

- **Windows · 任务计划程序**：新建基本任务，每天触发，操作为「启动程序」：
  - 程序：`python.exe`（你的 Python 路径）
  - 参数：`C:\path\to\workbuddy-checkin-qinglong\local\export_at.py`
  - 起始目录：`C:\path\to\workbuddy-checkin-qinglong`
  - 环境变量在任务里或用系统环境变量配置 `QL_URL` / `QL_USER` / `QL_PASS`
- **Linux / macOS · cron**：
  ```sh
  15 9 * * * cd /path/to/workbuddy-checkin-qinglong && \
    QL_URL=http://your_host:5700 QL_USER=your_user QL_PASS=your_pass \
    python3 local/export_at.py >> local/export_at.log 2>&1
  ```

然后青龙端「四、at 同步任务」会在 payload 更新后把 at 合并进凭据文件。
日志 `local/export_at.log` 只记录状态和剩余天数，不含令牌明文。

---

## 六、本地运行

环境：**Python 3.8+**，仅用标准库。

```bash
git clone https://github.com/like-tbmost/workbuddy-checkin-qinglong.git
cd workbuddy-checkin-qinglong
# 填好凭据后（见「二、2 配置凭据」）
sh scripts/wbd_score_daily.sh
```

---

## 📄 版权归属说明

- 本仓库的签到、旅行、活跃上报等核心脚本源自 WorkBuddy 官方签到技能与社区实现，原作者/版权归相应权利人所有。
- 本仓库由 **[@like-tbmost](https://github.com/like-tbmost)** 整理，仅做**青龙部署适配、凭据环境变量化、路径改造与文档补充**，并将源码中的作者/项目标识替换为整理者信息；原源码著作权仍归原权利人。
- 本仓库为个人使用整理分享，不含任何官方商标授权；如有侵权请联系删除。
- 使用本仓库产生的账号风险（令牌泄露、签到异常等）由使用者自行承担。
