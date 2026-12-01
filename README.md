# 校园信息聚合与 DDL 提醒助手 (`campus-info-hub`)

个人自用的多源校园通知聚合与截止时间（DDL）防漏看系统，覆盖 **学习通收件箱**、**杭州电子科技大学 & 深圳大学公开通知网站**、**QQ 群 (NapCat)**、**微信群 & 已关注微信公众号 (WeFlow / RSS)**。

## 核心特性

- **极简聚焦，零多余打扰**：
  - **关键词预判 + AI 兜底分类**：内置并可自定义「公示声明」与「需处理事项」关键词库——获奖名单公示、录取结果通报等自动归入「公示声明」且不产生伪截止时间；关键词无法确定时再交由 AI 分类。
  - **AI 语义查重与变更识别**：通过大模型判断是否为同一具体事项的重复转发或延期变更（区分不同学科竞赛、不同编号作业），仅在确有变更/重复时提示。
  - **发布与采集时间分离**：原平台发布时间与本系统采集日期（精确到日）独立记录与展示。
  - **四态流转与自动过期清理**：按 `未读 / 已读 / 已处理 / 已保存` 分类管理；未保存的通知默认在采集满 180 天（半年，可在设置页自定义天数）后自动清除，`已保存` 通知永久保留。
- **渠道状态透明**：顶部实时展示各渠道最近检查时间与异常原因（严格区分“暂无新消息”与“学习通登录过期 / 本地服务未开”）。
- **离线/在线双模提取**：未填大模型 API Key 时自动启用本地中文校园规则+日期引擎提取；填入 DeepSeek / 通义千问 / Gemini 等 OpenAI 兼容 Key 后自动切换高精度结构化提取。
- **NapCat QQ 提醒闭环**：待办事项临近截止（默认提前 24h、3h）或检测到疑似截止时间变更时，直接通过 QQ 消息提醒手机端。

---

## 一、本地快速启动

### 方式 1：一键启动（单端口同时托管前后端）
直接双击项目根目录下的 `start_local.bat`（或在 PowerShell 运行 `./start_local.ps1`），浏览器会自动打开：
- 聚合看板地址：`http://127.0.0.1:8000`

### 方式 2：前后端开发热重载模式
```powershell
# 终端 1：启动 FastAPI 后端
cd D:\repos\campus-info-hub\backend
uv run uvicorn app.main:app --reload --port 8000

# 终端 2：启动 React 前端开发服务 (http://localhost:5173)
cd D:\repos\campus-info-hub\frontend
npm run dev
```

---

## 二、各信息源接入配置步骤

### 1. Edge 浏览器学习通扩展
1. 打开 Edge 浏览器，地址栏输入 `edge://extensions` 并开启左侧 **「开发人员模式」**。
2. 点击 **「加载解压缩的扩展」**，选择目录：
   `D:\repos\campus-info-hub\browser-extension\.output\chrome-mv3`
3. 只要 Edge 中登录过一次学习通（`https://i.mooc.chaoxing.com/space/index`），扩展会在后台默认每 20 分钟自动静默同步新通知与正文；若 Cookie 失效，扩展图标会出现黄色 `EXP` 提示。

### 2. 杭电 & 深圳大学公开通知网站
- 系统已预置杭电教务处与深圳大学研招网示例栏目。
- 打开看板 **「渠道与爬虫管理」** 页面，可随时点击「立即同步」，或填入任意学院/部门公开通知列表页 URL 新增监控栏目。

### 3. QQ 群采集与个人提醒（NapCat）
1. 在 NapCat 网络设置中新建 **HTTP 客户端（HTTP 上报）**，URL 填写：
   `http://127.0.0.1:8000/api/ingest/onebot?access_token=campus-hub-local-token`
2. 如需接收临期 DDL 与变更 QQ 提醒：在 NapCat 开启 **HTTP 服务端**（默认 `http://127.0.0.1:3000`），然后在看板 **「AI 与提醒设置」** 中填入你的个人 QQ 号并点击「保存并发送测试 QQ 消息」。

### 4. 微信群与微信公众号（WeFlow / RSS）
1. 打开本机 **WeFlow**，进入 `设置 -> API 服务` 启动本地 API（默认 `http://127.0.0.1:5031`）。
2. 在看板 **「AI 与提醒设置」** 中：
   - 将「是否开启后端自动轮询本机 WeFlow」设为 **开启**；
   - 在白名单中填入你要监控的微信群名称（如 `24级计科通知群`）以及已关注的微信公众号名称（如 `杭电教务`）。
3. 若后续部署在云端且使用 `WeWe-RSS`，直接在「渠道与爬虫管理」选择 `标准 RSS` 填入订阅链接即可。

---

## 三、后续一键 Docker 部署上云

```bash
docker compose up -d --build
```
- 云端部署后，在看板设置页修改为强密码 `X-API-Token`，并将 Edge 扩展弹窗中的后端地址改为你的云服务器域名。
- 本机微信 WeFlow 可通过运行轻量同步代理将本地增量消息推送上云：
  ```powershell
  cd D:\repos\campus-info-hub\backend
  uv run python scripts/weflow_sync_agent.py --hub-url https://your-domain.com --token 你的Token
  ```

## 前端测试

在 `frontend` 目录运行 `npm ci` 安装依赖。使用 Node.js 22.12+（22.x）、24.x 或 26+。

- `npm test` 运行 Vitest 单元测试和 Testing Library 组件测试，`npm run test:watch` 用于开发时持续测试。
- `npm run test:e2e` 构建前端并用 Playwright 测试实际页面和 FastAPI 接口。先在 `backend` 目录运行 `uv sync`，再在 `frontend` 运行 `npx playwright install chromium`。已有 Edge 的机器也可在 PowerShell 设置 `$env:PLAYWRIGHT_CHANNEL = 'msedge'` 使用本机浏览器。
- E2E 服务使用本地端口 18753 和独立的临时 SQLite 数据库，测试期间关闭后台采集调度。
