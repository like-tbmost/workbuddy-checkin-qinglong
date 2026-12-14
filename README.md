# WorkBuddy 加油站签到 · 青龙面板版

> WorkBuddy「Buddy 加油站」**每日签到 + 派猫猫旅行 + 活跃上报**的青龙面板定时任务。
> 由 **[@like-tbmost](https://github.com/like-tbmost)** 整理分享。

仓库地址：`https://github.com/like-tbmost/workbuddy-checkin-qinglong.git`

---

## ⚠️ 先看这三句

1. **青龙容器抓不到 token**：青龙跑在服务器 / NAS 上，没有 WorkBuddy 客户端，令牌密钥只在客户端进程内存里。所以要在**装了客户端的本机**解密，再推给青龙。
2. **令牌等同账号钥匙**：`accessToken` / `refresh_token` 泄露会被盗号，不要外传、不要提交到 Git。
3. **账密只填自己的**：下面提示词里带 `your_` / `192.168.x.x` 的占位，全部换成你自己的信息。

---

## 一、新手推荐：用 WorkBuddy 一句话装好（最简单）

如果你本地装有 **WorkBuddy 客户端并已登录**，直接把下面这段提示词复制发给我，我会读完本仓库 README 后自动完成全部部署与验收。

### 📋 复制这段提示词

```text
请帮我在青龙面板部署 WorkBuddy 加油站签到项目（每日签到+派猫猫旅行+活跃上报）。

仓库：https://github.com/like-tbmost/workbuddy-checkin-qinglong.git

我的信息（请替换成你自己的）：
- 青龙面板地址：http://192.168.1.10:5700
- 青龙账号：your_user
- 青龙密码：your_pass
- Server酱 sendkey（可选）：your_sendkey

请按仓库 README 帮我完成：
1. 青龙新建脚本仓库并导入上面的仓库
2. 建「签到主任务」，定时 0 30 9 * * *（每天 09:30）
3. 配好 Server酱 推送（sendkey 我用上面给的）
4. 在我本机克隆仓库，配置 local/.env（青龙地址/账号/密码）
5. 本机先跑 python3 local/export_at.py --check 验证令牌，再跑全自动推送，确认「青龙凭据同步成功」
6. 本机设每天定时任务（每天 09:15 自动同步令牌）
7. 回青龙手动跑一次签到任务，确认日志出现 [RESULT] 签到成功

注意：全程不要把我的令牌、账号密码打印出来或发到任何外部地方。
```

### 🖼️ 操作画面示意

![用 WorkBuddy 一句话安装的画面示意](assets/workbuddy-install-flow.svg)

### ✅ 注意事项

- **本机要先登录 WorkBuddy 客户端并保持登录**——令牌从客户端登录态里解密，没登录就抓不到。
- 青龙地址要写**本机浏览器能打开**的地址；地址别带多余斜杠。
- 想关掉推送就删掉提示词里的 sendkey 那行，签到照常。
- WorkBuddy 会在本机生成 `local/.env`（含青龙账密），该文件已被 `.gitignore` 屏蔽，别手动上传。
- 令牌约 28 天有效，本机每天自动同步续期；只要客户端保持登录，就不用管它。
- 如果某步失败，把提示词再发一次让我继续排查即可。

---

## 二、手动安装（备选，简要）

不使用 WorkBuddy 时，按下面四步走：

1. **青龙导入仓库**：脚本管理 → 新建仓库，填上面的仓库地址。
2. **建定时任务**：新建任务 `WorkBuddy加油站 签到+派猫猫旅行`，命令 `sh /ql/data/scripts/workbuddy-checkin-qinglong/checkin.sh`，规则 `0 30 9 * * *`。青龙环境变量可选配 `SERVERCHAN_SENDKEY`。
3. **本机同步令牌**：克隆仓库到本机，`local/.env` 填青龙地址/账号/密码（`local/.env.example` 为模板），客户端保持登录，跑 `python3 local/export_at.py`（先 `--check` 验证）。
4. **设本机定时**：每天 09:15 自动跑 `local/export_at.py`；回青龙手动跑一次签到验收。

> 令牌通道、at 同步细节、FAQ 见下方。

---

## 三、令牌从哪来（遇到问题再看）

签到需要一个有效的 **accessToken（at）**，三条通道任选其一；按第一节自动部署时走的是通道 C+：

- **通道 C+（本方案默认）**：用缓存 at 直连，绕开 refresh token 轮换失效（`code=12153`）。本机工具每天把最新 at 合并进 `~/.workbuddy/checkin-rt.json`，at 约 28 天有效。
- **通道 C**：在凭据文件填 `rt`（refresh_token），脚本自动换 at。缺点是客户端后台刷新会轮换作废 rt。
- **通道 B**：`scripts/web_auth.py --setup-code` 用浏览器授权码，适合 macOS 等无本地登录态场景。

凭据文件示例（`config/checkin-rt.example.json`）：

```json
{ "rt": "YOUR_REFRESH_TOKEN_HERE", "at": "YOUR_ACCESS_TOKEN_HERE", "at_exp": 1900000000, "v": 1 }
```

青龙其它可选环境变量：`WORKBUDDY_RT_FILE`（凭据路径）、`WORKBUDDY_AT_PAYLOAD`（手动上传的 payload 路径）、`WORKBUDDY_SCORE_PUSH_CONFIG`（多渠道推送配置）。本机工具变量见 `local/.env.example`。

---

## 四、常见问题

- **`code=12153 refresh token revoked`**：按第一节用本机工具走缓存 at 直连即可绕开。
- **`--check` 提示找不到登录态**：先在本机客户端登录一次；一般无需手动加进程名（workbuddy/codebuddy 已自动发现）。
- **推送失败 / 连不上青龙**：核对地址账号密码、确认本机能打开青龙、`QL_SCRIPTS_DIR` 与实际目录一致。
- **Server 酱没推送**：确认 sendkey 有效、当日没超发送限额（测试多次容易撞限额，次日恢复）。

---

## 📄 版权归属说明

- 核心脚本源自 WorkBuddy 官方签到技能与社区实现，原作者 / 版权归相应权利人所有。
- 本仓库由 **[@like-tbmost](https://github.com/like-tbmost)** 整理，仅做青龙部署适配、凭据环境变量化、路径改造与文档补充，并将源码中作者标识替换为整理者信息；原源码著作权仍归原权利人。
- 本仓库为个人使用整理分享，不含官方商标授权；如有侵权请联系删除。
- 使用本仓库产生的账号风险（令牌泄露、签到异常等）由使用者自行承担。
