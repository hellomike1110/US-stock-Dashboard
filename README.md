# Personal US Stock Research & Trading System

个人美股投资研究与交易辅助系统（本地 Mac 运行，只读行情与复盘工具，不连接任何券商下单接口）。

## 本地启动方式（macOS）

```bash
cd /Users/mike/.gemini/antigravity/scratch/us-stock-research-system
./run_app.sh
```

启动后在浏览器访问：`http://localhost:8501`

## 运行单元测试

```bash
.venv/bin/pytest -v
```

## 安全说明

- 所有 API 密钥保存在本地 `.env`（已被 `.gitignore` 排除，权限 `600`）。
- Alpaca 适配器仅访问只读行情域名 `https://data.alpaca.markets/v2/stocks/...`，不涉及任何下单、持仓操作或资金接口。
