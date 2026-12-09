# PeanutMap Skill

[English](README.md) | [简体中文](README.zh-CN.md)

将 [PeanutMap 官方 Agent 指南](https://peanutmap.org/agent.md) 整理为可被 Agent 直接加载的 Skill，并附带一个零依赖查询 CLI。

> **非官方声明：** PeanutMap 尚未发布官方 Skill、MCP、SDK 或 CLI。本项目仅对公开 REST API 文档进行独立封装，不代表 PeanutMap 官方。请勿对外宣称官方身份，也不要编造包名、发现地址或工具。

## 目录结构

```text
peanutmap/
├── SKILL.md                    # Agent 入口：规则、工作流、成本与解释边界
├── references/
│   ├── api-reference.md        # 端点及请求/响应 Schema（OpenAPI 3.0.3 + 实测校正）
│   ├── dsl.md                  # DSL 语法、字段、限制与查询模式
│   └── costs-and-errors.md     # 配额模型、错误码与重试策略
├── scripts/
│   └── peanutmap.py            # 查询 CLI（仅使用 Python 标准库；不自动重试；密钥仅从环境变量读取）
└── tests/
    └── test_peanutmap.py       # 基于本地 Mock Server 的离线测试（20 个测试用例）
```

## 安装与启用

本 Skill 不会自动安装到全局目录。需要启用时，可以选择以下任意一种方式。

**方式一：复制**

```bash
cp -R peanutmap ~/.codex/skills/peanutmap
```

**方式二：创建符号链接**

```bash
ln -s "$PWD/peanutmap" ~/.codex/skills/peanutmap
```

确认加载：启动新会话，在可用 Skill 列表中检查是否出现 `peanutmap`。

## 配置

CLI 只接受通过环境变量传入的 API Key，不接受通过命令行参数、URL 或文件传入密钥。

```bash
read -r -s -p 'PeanutMap API Key: ' PEANUTMAP_API_KEY; printf '\n'; export PEANUTMAP_API_KEY
```

API Key 创建地址：

[PeanutMap 个人中心](https://peanutmap.org/#/account/personalcenter?tab=7)

注意事项：

- 新建密钥只显示一次。若密钥长度异常，请先确认是否完整复制。实测格式为 68 个字符：`buk_` + 64 位十六进制字符。
- 按需授予最小权限 Scope。
- `userinfo` 和 `search/policy` 为免费接口，但同样受速率限制。
- 不要将 API Key 粘贴到聊天、URL、日志、截图或代码仓库中。
- 本项目任何文件都不会保存 API Key。

## 快速开始

验证 API Key 并查看五个配额维度：

```bash
python3 scripts/peanutmap.py userinfo
```

查看结果窗口与时间策略：

```bash
python3 scripts/peanutmap.py policy
```

执行查询：

```bash
python3 scripts/peanutmap.py search 'ip="203.0.113.10" && port="443"' --page-size 1
```

预览请求，不消耗配额：

```bash
python3 scripts/peanutmap.py search 'port="443"' --dry-run
```

### 退出码

| 退出码 | 含义 |
|---|---|
| `0` | 成功 |
| `2` | 本地参数错误，未发送请求 |
| `3` | API 拒绝请求，仍会打印响应 body |
| `4` | 网络错误 |

## 本地测试

执行离线测试：

```bash
python3 -m unittest discover -s tests -v
```

测试使用本地 HTTP Mock Server，覆盖以下内容：

- 各子命令的请求路径。
- 字段名称，包括 `page_size` 与 `pageSize` 的区别。
- 时间参数。
- Cursor 参数透传。
- API Key 缺失处理。
- HTTP 429 错误映射。
- Dry-run 模式不发送请求。

测试不需要真实 API Key，也不会消耗 PeanutMap 配额。

## API 实测记录（2026-12-08）

以下结果使用用户提供的测试 Key，在真实 API 环境中验证。

本次验证总消耗：

- `api.request`：8
- `search.query`：8
- 月度配额：1000

| 调用 | 结果 |
|---|---|
| `userinfo` | `code: 0`；五个配额维度均为 1000；周期为 `2026-12-01` 至 `2027-01-01` |
| `policy` | `max_results=10000`、`default_months=1`、`max_custom_days=366`、`version=1` |
| `search 'port="443"' --page-size 1 --time-range 1m` | 返回数据；`total` 为 7,588,528，但 `accessible_total=result_window=10000` |
| 第二次 `search` | `used` 从 2 增加至 3；`charged=1`；`remaining` 与 `used` 一致 |
| `search 'body="dedecms"'` | 连续两次返回 `503 SERVICE_UNAVAILABLE`，错误信息为 `本地ES连接失败或超时`，未计费 |
| `body="dedecms" && country="CN"` | `code: 0`；`total` 为 153 |
| `body="dedecms" && port="80"` | `code: 0`；`total` 为 120 |
| `body="dedecms.com"` | `code: 0`；`total` 为 13 |

### 实测发现的差异

以下差异已经记录到对应的 reference 文件中。

**1. 首笔计费：`used` 增加 2**

第一笔付费请求中，`used` 增加了 2，而 `charged` 为 1。第二笔请求恢复为增加 1。

因此，不能将单次 `used` 的差值直接视为单价。判断配额消耗时，应参考 `charged` 和 `remaining`。

**2. `body_contents[]` 的响应结构与公开 OpenAPI 不一致**

实测响应结构：

```json
{
  "body_md5": "...",
  "body_sha256": "...",
  "bytes": 0,
  "hash_basis": "...",
  "host": "...",
  "primary": true,
  "url": "..."
}
```

公开 OpenAPI 描述的结构：

```json
{
  "id": "...",
  "sha256": "...",
  "md5": "...",
  "text": "...",
  "status": "...",
  "primary": true,
  "truncated": false
}
```

Reference 中同时记录了实测结构与官方文档结构，不进行未经验证的兼容性猜测。

**3. `technology_evidence[]` 的结构**

实测结构为 `{name}`。

`platform_labels[]` 可能返回空数组。

**4. `total` 可能远大于实际可访问结果窗口**

不能直接将 `total` 理解为实际能够获取的结果数量。

应通过 `accessible_total` 和 `result_window` 判断可访问结果范围，并据此限制结论。

## 维护与更新

官方文档可能发生变化，`agent.md` 中包含 Updated 日期。

下载最新文档：

```bash
curl -sSL https://peanutmap.org/agent.md -o /tmp/agent.md
```

```bash
curl -sSL https://peanutmap.org/api-guide.md -o /tmp/api-guide.md
```

```bash
curl -sSL https://docs.peanutmap.org/openapi.json -o /tmp/openapi.json
```

将下载的文档与 `references/` 中的文件进行对比，只更新已经确认的差异。

Schema 字段应同时通过 OpenAPI 规范和实际 API 行为进行确认。不要仅凭单一来源就将字段写入 reference。

发布更新前至少完成：

1. 运行完整离线测试。
2. 使用 `--dry-run` 验证请求构造。
3. 检查所有已记录的 Schema 差异。
4. 确认代码仓库中没有 API Key 或其他敏感信息。

## 免责声明

本项目为独立的非官方项目，与 PeanutMap 不存在官方开发、维护、背书或发行关系。

所有 API 行为和配额观察均基于验证时可获取的文档及测试记录。实际 API 行为、配额和服务可用性可能发生变化。