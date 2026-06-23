# API Test Agent

一个面向测试工程师的接口自动化 Agent：先阅读 Markdown 接口文档，生成运行上下文清单；你补充 `base_url`、`token`、`character_id`、`uid` 等变量后，再生成并执行标准接口测试，最后输出 Markdown + JSON 报告。

第一版是零第三方依赖的 Python CLI，适合先在本地和测试环境跑通。

## 工作流

如果想用小网页操作：

```bash
cd api-test-agent
./web.command
```

然后打开：

```text
http://127.0.0.1:8787
```

网页里填 `character_id`、邮箱、验证码，点“预览计划”或“正式执行”即可。

如果你更想用桌面小窗口：

```bash
cd api-test-agent
./desktop.command
```

桌面窗口里同样填 `character_id`、邮箱、验证码，然后点按钮执行。

最简单的方式是直接运行交互式菜单：

```bash
cd api-test-agent
python3 agent.py
```

也可以用更短的方式：

```bash
cd api-test-agent
./run.command
```

然后按菜单选择：

- `1`：分析接口文档，生成需要填写的 YAML。
- `2`：预览测试计划。
- `3`：只预览执行，不真正请求接口。
- `4`：正式执行接口测试。

下面是完整命令行方式，适合以后接 CI 或需要精确控制参数时使用。

```bash
cd api-test-agent
PYTHONPATH=src python3 -m api_test_agent.cli inspect --doc docs/sample-api.md --output configs/context.generated.yaml
```

编辑 `configs/context.generated.yaml`，补充测试环境信息。

```bash
PYTHONPATH=src python3 -m api_test_agent.cli plan --doc docs/sample-api.md --context configs/context.generated.yaml
```

确认计划没问题后执行：

```bash
PYTHONPATH=src python3 -m api_test_agent.cli run --doc docs/sample-api.md --context configs/context.generated.yaml
```

只预览、不请求接口：

```bash
PYTHONPATH=src python3 -m api_test_agent.cli run --doc docs/sample-api.md --context configs/context.generated.yaml --dry-run
```

## 命令说明

- `inspect`：只解析文档，不发请求，生成上下文 YAML。
- `plan`：读取文档和 YAML，生成测试计划。
- `run`：执行测试并输出 `reports/report.md` 和 `reports/report.json`。

默认情况下，`POST/PUT/PATCH/DELETE` 会在执行前要求输入 `yes` 确认。Admin 接口会在确认清单中标记为 `[ADMIN]`。

## 支持的 Markdown 格式

第一版优先支持这种接口文档写法：

````md
### 3.2 同步生成拍立得

`POST /api/v1/chat/polaroid/generate`

**Request**

```json
{
  "character_id": "12345",   // 必填
  "conversation_id": "67890" // 可选
}
```

**Response.data**

```json
{
  "polaroid_id": "111",
  "image_url": "https://example.com/a.png"
}
```
````

## 上下文 YAML

`inspect` 会生成类似：

```yaml
base_url: "https://test.example.com"
auth:
  type: "bearer_token"
  token: "your-login-token"
variables:
  character_id: "12345"
  conversation_id: ""
  idempotency_key: "uuid-auto"
safety:
  confirm_write_operations: true
  mask_sensitive_data: true
  skip_admin_operations: true
runner:
  timeout_seconds: 60
```

请求体里出现同名字段时，Agent 会用 `variables` 里的值覆盖文档示例值。`idempotency_key: "uuid-auto"` 会在运行时自动生成 UUID。

默认会跳过 Admin / 高风险接口，所以普通需求测试时不需要填写 Admin 接口专用的 `user_id`。如果确实要测试 Admin 接口，把 `safety.skip_admin_operations` 改成 `false`，再补充对应变量。

## 让 Agent 登录拿 token

如果不想抓包复制 token，可以把 `auth.type` 改成 `login`。Agent 会在正式执行前先调用登录接口，拿到 token 后再请求后面的业务接口。

最稳的方式是手动输入邮箱和验证码：

```yaml
auth:
  type: "login"
  login_path: "/api/v1/login"
  method: "POST"
  token_json_path: "data.token"
  body:
    email: "__ASK__"
    code: "__ASK__"
```

运行正式测试时，Agent 会问你输入邮箱和验证码，然后自己调用登录接口拿 token。

示例文件：

```text
configs/manual-login.example.context.yaml
```

如果你想让 Agent 自动读取邮箱验证码，也可以配置 IMAP：

自动邮箱验证码示例：

```yaml
base_url: "https://test.example.com"
auth:
  type: "login"
  login_path: "/api/v1/login"
  method: "POST"
  token_json_path: "data.token"
  token_header: "Authorization"
  token_prefix: "Bearer"
  body:
    email: "qa_test@example.com"
    code: "__EMAIL_CODE__"
email_code:
  type: "imap"
  request_path: "/api/v1/auth/email/code"
  request_method: "POST"
  request_body:
    email: "qa_test@example.com"
  host: "imap.example.com"
  port: 993
  username: "qa_test@example.com"
  password: "__ASK__"
  mailbox: "INBOX"
  subject_keyword: "验证码"
  code_regex: "\\d{6}"
  wait_seconds: 60
```

说明：

- `login_path`：登录接口路径。
- `token_json_path`：登录响应里 token 的位置，比如响应是 `{"data":{"access_token":"xxx"}}`，就写 `data.access_token`。
- `code: "__EMAIL_CODE__"`：运行时自动从邮箱读取验证码。
- `email_code.request_path`：发送邮箱验证码的接口；如果登录接口本身触发验证码，可以留空。
- `email_code.host` / `username`：测试邮箱的 IMAP 配置。
- `email_code.password: "__ASK__"`：运行时输入邮箱 IMAP 密码/授权码，不会保存在 YAML。
- `code_regex`：验证码提取规则，默认提取 6 位数字。

如果你们的 app 登录有图片验证码、滑块、人机校验、设备签名或加密参数，第一版不会绕过这些风控；需要后端提供测试登录接口，或者你配置一套测试环境可用的登录接口。

## 当前测试策略

- 正常请求：按文档示例 + YAML 上下文生成。
- 缺少必填字段：删除必填字段后请求。
- 类型错误：把必填字段替换成明显错误类型。
- 简单边界：已内置 `gender=invalid`、`quantity=501`、`count=0`。

断言规则优先：

- HTTP 状态码是否合理。
- 响应是否为 JSON。
- 成功用例的 `code` 是否为 `0`。
- `Response.data` 中记录的字段是否存在。
- 异常用例是否返回非成功业务标记。

报告会默认脱敏 `Authorization`、`token`、`password`、`secret`、`cookie` 等字段。

## 怎么看报告

优先打开 `reports/report.md`。

先看“总览”：

- `疑似接口问题`：优先排查，可能需要提 bug。
- `环境/网络/鉴权导致未完成`：通常不是接口 bug，先检查 `base_url`、token、网络权限或测试环境。

再看“结论清单”：

- `疑似接口业务错误`：正常请求返回了非 0 业务码，先确认测试数据是否正确。
- `疑似接口契约不一致`：响应字段和文档不一致，可能是接口漏字段或文档过期。
- `疑似参数校验缺失`：缺必填、类型错误、非法边界值时接口仍返回成功。
- `响应格式错误`：接口没有返回合法 JSON。

最后看“疑似问题详情”里的请求体和响应体，把证据贴给研发即可。
