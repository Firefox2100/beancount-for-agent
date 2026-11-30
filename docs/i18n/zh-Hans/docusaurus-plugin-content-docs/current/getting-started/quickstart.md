---
title: 快速开始
---

下面会用 Docker 运行服务，开启 MCP 端点和不记名令牌验证，并将账本放在你自己管理的目录中。

## 1. 构建镜像

目前还没有发布预构建镜像，需要从仓库构建：

```bash
git clone <repository> beancount-for-agent
cd beancount-for-agent
docker build -t beancount-mcp:local --build-arg VERSION=0.1.0 .
```

`VERSION` 只是一个标签。构建环境无法读取 Git 历史中的版本号，所以需要手动传入。

## 2. 选择数据位置

创建两个目录：一个存放账本，另一个存放部署文件。

```bash
mkdir -p ~/finance/data ~/finance/service
```

容器以用户 ID `1000` 运行并写入数据目录，因此该用户必须对目录有写权限。

## 3. 填写设置

创建 `~/finance/service/.env`。可以用任意安全的随机源生成令牌：

```bash
cat > ~/finance/service/.env <<EOF
BEANCOUNT_MCP_AUTH_TOKEN=$(openssl rand -hex 24)
BEANCOUNT_MCP_MCP_ENABLED=true
BEANCOUNT_MCP_LAYOUT=yearly
BEANCOUNT_MCP_AGENT_APPROVAL_REQUIRED=true
EOF
chmod 600 ~/finance/service/.env
```

令牌保护整个服务。请妥善保管，不要让代理看到它。详见[安全模型](../concepts/security.md)。

## 4. 编写 Compose 文件

```yaml title="~/finance/service/compose.yaml"
services:
  beancount-mcp:
    image: beancount-mcp:local
    restart: unless-stopped
    env_file: .env
    ports:
      - "127.0.0.1:8421:8000"
    volumes:
      - /home/you/finance/data:/data
```

端口刻意只绑定到 `127.0.0.1`。如果要让其他设备访问，请放在能提供 TLS 和额外访问控制的网关之后。

## 5. 启动并检查

```bash
cd ~/finance/service
docker compose up -d
```

不携带令牌时，API 会拒绝请求；携带正确令牌时，会返回空列表：

```bash
curl -s localhost:8421/ledgers                              # 401，缺少或令牌无效
curl -s -H "authorization: Bearer <token>" localhost:8421/ledgers   # []
```

网页界面位于 `http://127.0.0.1:8421/ui/`。使用同一枚令牌登录。

## 从源码运行

用于开发，或者你不想使用容器时：

```bash
uv sync
cp .env.example .env     # 然后编辑该文件
uv run beancount-mcp
```

默认监听 `127.0.0.1:8000`。所有设置请参考[配置](configuration.md)。

## 下一步

[创建第一本账](first-ledger.md)。
