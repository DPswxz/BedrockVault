# BedrockVault

跨平台（macOS / Mac mini / Windows / Linux）Minecraft 基岩版市场追踪与个人 Add-On 库管理服务，内置 SQLite 后台定时采集、热销榜、价格变动历史、多图预览与全景图漫游、模组历史更新记录，以及微软账号登录查看个人 Xbox 资料、游戏数据与已购 Add-On 库存。

## 核心功能

- **热销榜 & 市场目录**：支持付费热销榜、全站目录、分类筛选（Add-On / 地图世界 / 混搭包 / 材质包 / 皮肤包）、`Ctrl+K` 全局搜索、网格/列表双视图切换，悬浮卡片支持直接翻看预览图。
- **高清截图 & 全景图预览**：详情页上下展示多张高清截图（支持鼠标拖动/滚轮滑动/全屏灯箱）与交互式全景图漫游，附带 `Details`、PlayFab 真实 5★–1★ 评分分布、官方 `Changelog` 与 `历史更新记录`。
- **微软账号 & 个人主页**：微软官方 OAuth2 设备码安全登录，令牌仅保存在本机 SQLite；可查看 Xbox 头像、总玩家分数、Minecoins 余额、已购资产总估值、Minecraft 游玩时长/挖掘方块/击杀生物统计及各平台成就进度。
- **每日定时采集（SQLite 零配置）**：默认每天 `04:00`、`10:00`、`16:00`、`22:00` 自动抓取并记录版本变更与价格变动，可在网页「采集调度」页自由修改时间点。

---

## 在 Mac mini / macOS 上部署

### 1. 克隆项目并一键启动

```bash
git clone https://github.com/DPswxz/BedrockVault.git
cd BedrockVault
chmod +x start_mac.sh
./start_mac.sh
```

本机访问：http://127.0.0.1:8765

### 2. 允许局域网其他设备（手机 / iPad / 电脑）访问

```bash
BMT_HOST=0.0.0.0 BMT_PORT=8765 ./start_mac.sh
```

随后在局域网任意设备打开 `http://<你的Mac-mini局域网IP>:8765` 即可。

### 3. Mac mini 后台常驻运行（关闭终端不停止）

```bash
nohup env BMT_HOST=0.0.0.0 BMT_PORT=8765 ./start_mac.sh > bedrockvault.log 2>&1 &
```

查看运行日志：

```bash
tail -f bedrockvault.log
```

停止后台服务：

```bash
pkill -f "python.*run.py"
```

---

## 用 Docker Desktop 运行现有的 Mac mini 部署

本机 Docker Desktop 使用 Apple Virtualization Framework 和 VirtioFS。启动脚本把 MX500 上的 `BedrockVault/BedrockVaultData.sparsebundle` 挂载到 `/Volumes/BedrockVaultData`，容器使用其 `data/marketplace.db`。直接在 ExFAT 目录上运行容器时，并发写入测试无法通过。

```bash
export PATH="$HOME/.docker/bin:/Applications/Docker.app/Contents/Resources/bin:$PATH"
export BMT_CONTAINER_USER="$(id -u):$(id -g)"
docker --context desktop-linux compose up -d --build
docker --context desktop-linux compose ps
```

容器发布到本机的 `127.0.0.1:8765`，公网转发使用这个端口。Mac 用户登录且 MX500 接好后，LaunchAgent 会挂载映像、启动 Docker Desktop 和容器。部署目录更新代码后，通过 `docker --context desktop-linux compose up -d --build` 重建并应用。

## 在 Windows 上运行

双击运行 `start_windows.bat`，或在 PowerShell 中执行：

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe run.py
```

## 环境变量（可选）

| 变量名 | 默认值 | 说明 |
| --- | --- | --- |
| `BMT_HOST` | `127.0.0.1` | 监听地址（局域网访问设为 `0.0.0.0`） |
| `BMT_PORT` | `8765` | 监听端口 |
| `BMT_SYNC_TIMES` | `04:00,10:00,16:00,22:00` | 每日定时采集时间点（本地时间，逗号分隔） |
| `BMT_SYNC_MAX_PAGES` | `10` | 每次同步抓取的最新目录分页数（每页 50 条） |
