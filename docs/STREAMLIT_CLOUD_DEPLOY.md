# Streamlit Community Cloud 24/7 免费上线指南（方案一）

本项目已完成全部云端适配（支持 `st.secrets`、冷启动自动拉取 TSLA 真实行情与中文新闻、公网默认只读 + 管理员口令解锁同步）。按以下 3 步即可获得永久固定的 HTTPS 分享网址（\$0 / 月，关电脑后 24 小时依然可看）：

---

## 第 1 步：把本项目推送到你的 GitHub 仓库

1. 登录 [github.com](https://github.com) → 点击右上角 **`+` → `New repository`**。
2. 仓库名例如填 `us-stock-research-system`（**Public** 或 **Private** 均可，Streamlit Cloud 免费版支持私有仓库），不要勾选初始化 README，点击 **Create repository**。
3. 在 Mac 终端运行以下命令（把 `<你的GitHub用户名>` 替换为你自己的用户名）：

```bash
cd /Users/mike/.gemini/antigravity/scratch/us-stock-research-system
git remote add origin https://github.com/<你的GitHub用户名>/us-stock-research-system.git
git push -u origin main
```

> **安全确认**：`.gitignore` 已严格排除 `.env`、`data/*.db`、`.venv/` 和桌面 `.app`，你的 API Key **绝对不会**上传到 GitHub。

---

## 第 2 步：在 Streamlit Community Cloud 一键部署

1. 打开 [share.streamlit.io](https://share.streamlit.io)，点击 **Continue with GitHub** 登录并授权。
2. 点击 **Create app** → 选择 **Yup, I have an app**（Deploy a public/private app from GitHub）：
   - **Repository**：选择 `us-stock-research-system`
   - **Branch**：`main`
   - **Main file path**：`app/Home.py`
   - **App URL**：自定义你喜欢的固定网址（如 `tesla-research-workbench.streamlit.app`）
3. 点击 **Advanced settings...**：
   - **Python version**：选择 `3.12` 或 `3.13`
   - 在 **Secrets** 文本框中填入以下 TOML 配置（把值替换为你的真实 Key，并自定义一个你自己的管理员口令）：

```toml
MARKET_DATA_PROVIDER = "alpaca"
ALPACA_API_KEY = "填入你本地 .env 中的 ALPACA_API_KEY"
ALPACA_API_SECRET = "填入你本地 .env 中的 ALPACA_API_SECRET"
ALPACA_DATA_FEED = "sip"
PUBLIC_READ_ONLY = "true"
ADMIN_PASSCODE = "自定义一个你的管理员口令例如 my2026admin"
```

4. 点击 **Deploy!**，等待约 2 分钟完成构建即可上线！

---

## 第 3 步：上线后的使用与分享方式

- **发给朋友观看（只读，不可修改）**：直接把主网址发给她即可，例如：
  `https://tesla-research-workbench.streamlit.app`
  因为配置了 `PUBLIC_READ_ONLY = "true"`，所有打开该网址的人**默认就是只读访客模式**，看不到同步/重算/添加标的按钮。
- **你自己手动触发同步更新（管理员模式）**：在网址后面加上你设置的口令参数即可解锁同步按钮：
  `https://tesla-research-workbench.streamlit.app/?admin=my2026admin`
- **冷启动自动加载**：首次访问或休眠唤醒时，若云端容器内尚无缓存，系统会自动拉取 TSLA 全周期真实行情与最新中文新闻（约 10~15 秒），无需手动干预。
