# 动态模式安全护栏

本文件是 `dynamic` 模式的硬约束。`dynamic-test-runner`、`SKILL.md`、`scripts/http_probe.py` 都必须遵守。**任何一条不满足 → 该组标「未执行（原因）」，绝不标「通过」。** 动态执行阶段**只允许 1 次 Bash 调用、≤6 轮工具往返**（见 `context-budget.md` R7），全部用例一次提交；写用例、造数、启服务、token 等确认一律在阶段 1 完成。

## 1. 环境与地址白名单

- base URL 必须由用户在本次会话**明确提供**，且明确为测试环境。插件不得猜测、不得从配置文件里自动取生产地址。
- 校验顺序：解析 URL → 协议只允许 `http/https` → 取 host → 与用户显式提供的允许列表精确比较 → 解析 IP 后再次校验。无条件拒绝环回、链路本地、多播、IETF 保留地址与云元数据地址（`169.254.169.254`）；**私有内网地址允许，但必须由用户显式列入允许列表**（测试环境常在内网，一刀切禁止会让动态模式不可用）。
- **生产地址特征命中即终止动态部分**，不发起任何请求。特征包括（非穷举）：
  - host 含 `prod`、`production`、`online`、`live`、`real` 等生产语义；
  - 云元数据 `169.254.169.254`、`metadata.google.internal`；
  - 不在用户允许列表内的域名或公网 IP；
  - 使用非标准端口且无法说明用途。
  - `api.`、`pay`、`trade` 等前缀属于「需用户确认」，脚本以**允许列表**为最终判据，不单独拦截。
- 关闭自动重定向（脚本把 301/302 作为结果并标注「重定向被阻止」，不跟随）；若业务确需跟随，须逐跳重新校验 host 与 IP。标准库发起请求时会再次解析 DNS，严格防 DNS rebinding 需固定 hosts —— 脚本输出的 `note` 字段会提示该残余风险。
- 请求路径必须是相对路径，禁止 `..`、绝对 URL、协议切换、`@` 混淆；参数拼进 URL 前必须编码。

## 2. 服务启动

- 交互二选一：**插件自动启服务** / **用户已启动，只调接口**。
- 「自动启服务」：启动命令在**阶段 1** 原样展示并获确认；执行时与用例调用**合并进同一次 Bash**，由 `http_probe.py` 轮询 `QA_HEALTH_PATH` 等待就绪（**超时 30s**）；失败立即终止动态部分并写明原因。不执行 `mvn clean install`、不打包、不部署。
- 「用户已启动」：由同一次 Bash 内的 `http_probe.py` 做健康检查；不可达即全部用例标「未执行（服务不可达）」。
- 两种方式都不允许访问生产地址，都不允许修改被扫项目的代码、配置或数据库。

## 3. 凭据处理（token 单项放宽，其它高危凭据保持现状）

### 3.1 token（本次唯一放宽项）

token 本身是加密串，测试调用中出现明文没什么影响。**允许且必须**在执行动态用例的**那一次 Bash 工具调用参数**中携带 token 原文，用于 HTTP 请求头注入：

- 合法形式：`QA_TOKEN='<JWT原文>'` + `QA_AUTH_HEADER='<用户提供的 header key>'`；或等价 `curl -H '<用户提供的 key>: <JWT原文>' ...`。
- **不得**因「禁止明文写入 shell 命令」把 `QA_TOKEN` 留空、用虚构变量代替（如 `$QA_SESSION_TOKEN`）、或把用例标成「凭据缺失」。用户已提供却未注入属于插件缺陷；**但不得整批重跑第二次 Bash**，按 §6 标「未执行（token 注入失败）」并列入待人工确认。
- **任何脱敏、掩码、护栏都不得影响鉴权**：用户提供的「token 原文 + 对应 header key」必须**原样**注入该 header —— 不得删掉 header、不得把值换成掩码、不得自动加 `Bearer ` 前缀、不得换成别的 key。掩码只作用于**输出产物**，绝不作用于实际发出的请求头。
- **header key 由用户随 token 一并提供**，可能是 `x-access-token`、`x-auth-token`、`token`、`Authorization` 等任意值。插件**不预设、不猜测、不改写**；默认原样注入、不自动加任何前缀，仅当用户明确要求时才加 `Bearer `。
- token 仍**禁止**写入任何文件、用例 JSON、报告、日志、最终终端回显；在这些产物中一律掩码。禁止 `echo` token、`set -x`、命令替换回显；调用结束不留副本（不 `export` 给后续调用、不写临时文件、不写 shell 历史）。
- 明文会出现在本次会话的命令记录中，**由用户自行承担，建议用后轮换**；采集 token 时提示一次该风险即可，不反复打断。

### 3.2 其它高危凭据（保持现状，一字不松）

密码、测试账号 ID、AK/SK、密钥、手机号、身份证、银行卡等**全部维持原保护规则**：

- 只存在于本次会话内存 / 本次进程环境变量；**不写文件、不写用例 JSON、不写报告、不写日志、不进最终终端回显，一律掩码**；**不得出现在 Bash 调用参数中**。
- 掩码规则：`token/password/secret/Authorization/Cookie/手机号/身份证/银行卡` 等 → 保留前 2–4 位与后 4 位，中间 `****`；短值整体 `****`。
- 用例 JSON 里不得包含任何凭据；`scripts/http_probe.py` 的 `redact()` / `safe_params()` 保持不变。
- 执行结束后不保留环境变量副本；不新增任何透传通道。

> 3.1 的例外**仅适用于 token**，不适用于密码等其它高危凭据。若某条规则同时涉及两类凭据，一律按「token 按 3.1、其它按 3.2」分别处理，不得整体放宽。

## 4. 请求执行约束

- 请求一律经 `scripts/http_probe.py`（或等价受控方式）：方法白名单、单请求超时、并发上限、总时长上限、连续 5xx 熔断、响应体截断与脱敏。
- 默认只跑**只读**用例；`mutating` 按**业务写语义**判定，**不是按 HTTP 方法**——Controller 用 `@PostMapping` 承载的只读查询，用例显式标 `mutating: false` + `read_only_method: true` 时按只读执行，不得产出「只读语义接口无法触达」类误报。
- 任何 `mutating=true` 的用例（写、删、下单、转账、审批，**G04/G05 共 5 条**）由**主流程阶段 1 一次性批量确认**（一次 AskUserQuestion），结果写入 `SCAN_CONTEXT.allow_mutating` 与任务提示；`dynamic-test-runner` 内**不再询问、不再逐条确认**。脚本按 `QA_ALLOW_MUTATING` + 用例 `confirmed` 双开关执行，未确认标「未执行（用户未授权写操作）」。
- **造数/清数/改库默认禁止**，仅当主流程阶段 1 用户明确授权 `allow_data_ops=true`、且仅测试环境、经 `http_probe.py` 受控 HTTP 用例执行（用例标 `data_ops: true`）时才允许，脚本再校验 `QA_ALLOW_DATA_OPS=true` + `QA_ALLOW_MUTATING=true` + `confirmed=true` 三重条件。插件**不直连 DB、不自动拼 SQL、不修改被扫项目代码与配置**；未授权的相关用例标「未执行（用户未授权造数/清数/改库）」。G08 默认只做只读落库核对。
- G10 只做低并发探测（并发 ≤3、单接口请求数 ≤5），`QA_TOTAL_TIMEOUT` 默认 **180s** 是**一次提交全部 50 条用例的调度预算**，不是压测时长；**禁止压力测试**。
- 出现连续 5xx / 超时 / 熔断时立即停止并写明原因，已执行结果照常回收。
- 保持 TLS 证书校验开启，禁止关闭主机名校验。

## 5. `scripts/http_probe.py` 约定

纯 Python 标准库，接口（以下为 bash 语法，Windows 请用 Git Bash；`PLUGIN_ROOT` 为插件根目录绝对路径，由入口命令解析 `${CLAUDE_PLUGIN_ROOT}` 得到）：

```bash
# 全部 G01–G10 用例由编排流程一次构造，经 stdin 管道传入（不落盘、不含任何凭据）
# 这是动态执行阶段唯一一次 Bash 调用；自动启服务命令可放在本命令之前串联
printf '%s' '<用例JSON>' | \
QA_BASE_URL="<测试环境地址>" \
QA_ALLOWED_HOSTS="<逗号分隔的允许 host>" \
QA_TOKEN='<用户本次提供的 token 原文>' \
QA_AUTH_HEADER='<用户提供 token 时一并提供的 header key>' \
QA_TOKEN_PREFIX='' \
QA_TIMEOUT=5 \
QA_MAX_CONCURRENCY=3 \
QA_TOTAL_TIMEOUT=180 \
QA_DIGEST_CHARS=160 \
QA_HEALTH_PATH="<健康检查相对路径>" \
QA_HEALTH_TIMEOUT=30 \
QA_ALLOW_MUTATING=false \
QA_ALLOW_DATA_OPS=false \
python "$PLUGIN_ROOT/scripts/http_probe.py"
```

- `QA_AUTH_HEADER` 的 key **由用户随 token 一并提供**，示例里只是占位，插件不得预设为 `Authorization`、不得猜测、不得改写。
- `QA_TOKEN_PREFIX` 默认空 = 原样注入；只有用户明确要求加前缀时才设为 `Bearer `。
- **token 原文只出现在这一次 Bash 调用的参数里**：不写文件、不 `export` 给后续调用、不复用、调用结束不留副本；用例 JSON 与命令行里都不出现其它凭据。
- **不得对 header key 或 token 做掩码 / 改写 / 自动加前缀，否则鉴权失效**；不得因任何护栏把 `QA_TOKEN` 留空。
- token 含单引号时用 `'...'\''...'` 形式转义，或改用双引号包裹并转义 `$`、反引号、`\`，避免命令被截断；转义只改变 shell 表示，不改变最终注入的 header 值。
- **本例外仅适用于 token，不适用于密码等其它高危凭据**。
- 若目标 host 命中生产语义关键字（如含 `real`），请改用已列入允许列表的 IP 或换用不含该关键字的测试域名，不要关闭校验。

- stdin：**一次提交全部 G01–G10 用例数组**（≤50 条），字段见 `dynamic-cases.md`（`id/group/endpoint/method/params/expected/assertions/mutating/read_only_method/param_location/data_ops/confirmed`）。`method` 必须取自阶段 3 的接口方法清单，禁止默认 GET；只读语义 POST 标 `read_only_method: true`；`expected` 在 `assertions` 为空时由脚本补最小断言。写操作用例须带 `confirmed: true`（主流程**阶段 1 一次确认**后统一置位）；造数/清数/改库用例还须 `data_ops: true`。
- 写操作的双重开关：`QA_ALLOW_MUTATING=true` **且** 用例 `confirmed=true`，缺一即标「未执行（用户未授权写操作）」；造数/清数/改库用例还须 `QA_ALLOW_DATA_OPS=true`，缺一标「未执行（用户未授权造数/清数/改库）」。
- stdout：每行一个 JSON 结果对象（脱敏后），含 `id/status/http_status/assertions_result/elapsed_ms/result_digest/errors/mutating/data_ops`；`result_digest` 默认 ≤160 字（`QA_DIGEST_CHARS`）。末尾输出一行汇总 `{"type":"summary", ...}`（含 `token_injected`、`auth_header`、`allowed_host`、`resolved_ips`、`aborted`、`health_ok`、`health_reason`、`allow_mutating`、`allow_data_ops`、`total_timeout`、`note`，**均不含明文**）。
- 退出码：`0` 正常；`2` 配置/白名单/协议校验拒绝（含「提供了 token 但缺少 header key」）；`3` 熔断或总时长超限。
- 脚本不做任何写文件操作，不输出完整原始响应报文，不输出凭据。
- Bash/Python 不可用 → 动态组整体标「未执行（执行环境不可用）」，静态结论照常输出。

## 6. 状态文案（必须原样使用）

| 情况 | 状态文案 |
|---|---|
| 服务起不来 | `未执行（服务不可达）` |
| 用户拒绝提供凭据 | `未执行（凭据缺失）` |
| token 注入失败 | `未执行（token 注入失败：请检查 QA_TOKEN 与 QA_AUTH_HEADER 是否随单次 Bash 调用原样传入）` |
| 生产地址特征 | `未执行（拒绝生产地址，动态部分已终止）` |
| 写操作未获授权 | `未执行（用户未授权写操作）` |
| 无只读核对手段 | `未执行（无只读核对手段）` |
| 未授权造数/清数/改库 | `未执行（用户未授权造数/清数/改库）` |
| 接口方法不匹配 | `未执行（接口方法不匹配）` |
| 执行环境不可用 | `未执行（执行环境不可用）` |
| 熔断/超时 | `未执行（熔断或总时长超限，已执行结果见清单）` |
| 静态模式生成 | `生成待执行` |

**禁止**把这些状态写成 `通过`、`无问题`、`不适用`；报告结论必须相应降级为「需补测」。用户已提供 token + key 但注入失败时，用「token 注入失败」状态，**不得**写成「凭据缺失」或「通过」，也**不得整批重跑第二次 Bash**。`QA_TOTAL_TIMEOUT` 超预算的用例复用「未执行（熔断或总时长超限，已执行结果见清单）」逐条标注，不静默丢失。
