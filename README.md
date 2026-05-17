# Travel Assistant Agent

一个用 Python 实现的旅行助手示例：

- 前端页面收集城市、日期、偏好、出行方式
- 后端接入 Qwen3-Max 生成行程，并用流式响应逐段返回
- 每个景点都带配图
- 包含预算估算和每日安排

## 本地运行

```bash
python3 -m venv .venv_travel
.venv_travel/bin/pip install -r requirements.txt
.venv_travel/bin/uvicorn app:app --reload --port 8000
```

如果你要启用 Qwen3-Max，请先设置环境变量：

```bash
export DASHSCOPE_API_KEY="你的 key"
export DASHSCOPE_BASE_URL="https://dashscope.aliyuncs.com/compatible-mode/v1"
export QWEN_MODEL="qwen3-max"
```

然后在浏览器打开：

```text
http://127.0.0.1:8000
```

## Docker 部署

先准备环境变量文件：

```bash
cp .env.example .env
```

编辑 `.env`，填入你的 `DASHSCOPE_API_KEY`。

启动：

```bash
docker compose up -d --build
```

访问：

```text
http://127.0.0.1
```

Docker 里默认使用 Nginx 作为反向代理，SSE 流式输出也已经做了必要配置。

常用命令：

```bash
docker compose logs -f
docker compose ps
docker compose down
```

## 阿里云 ECS 生产部署

推荐配置：

- `2 vCPU / 4 GB`
- `40 GB` 以上系统盘
- 地域优先香港或海外，若是中国内地地域先完成备案
- 安全组只开放 `22`、`80`、`443`

推荐目录结构：

```text
/opt/travel-assistant
├── .env
├── docker-compose.prod.yml
├── Dockerfile
├── nginx/
│   └── default.prod.conf
└── certs/
    ├── fullchain.pem
    └── privkey.pem
```

在 ECS 上的执行步骤：

```bash
git clone <你的仓库地址> /opt/travel-assistant
cd /opt/travel-assistant
cp .env.example .env
# 编辑 .env，填入 DASHSCOPE_API_KEY
# 把 SSL 证书放到 /opt/travel-assistant/certs/
docker compose -f docker-compose.prod.yml up -d --build
```

验证：

```bash
curl http://127.0.0.1/health
curl -k https://127.0.0.1/health
curl -k https://127.0.0.1/health/llm
```

如果你要先不上 HTTPS，可以临时用开发版：

```bash
docker compose up -d --build
```

如果后面要更新代码：

```bash
git pull
docker compose -f docker-compose.prod.yml up -d --build
```

## 说明

- 费用是估算值，适合做行程规划参考
- 出发地是可选项，填写后更容易细化交通预算
- 如果没配置模型密钥，或者模型服务不可用，后端会直接报错
- 可以访问 `/health/llm` 快速检查模型连通性
- 可以访问 `/health` 检查服务进程是否正常
- 详细日志会写到 `logs/travel_assistant.log`
