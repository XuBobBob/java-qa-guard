# java-qa-guard

面向 **Java / Spring Boot 服务端**的交付质量门禁插件：联调前自己先自测一轮、上线前做安全自查，按专业全量清单扫描，并把结论写成 **Markdown + HTML 双份报告** 放到桌面。

报告中每条问题都会列出：**问题位置、可能导致的问题、严重程度、解决方案**（修复思路 + 完整最小可编译修复代码 + 改后校验），并给出上线门禁结论与 44 组检查覆盖表。

> 这是 AI 辅助的代码审查插件，**不替代**专业漏扫、渗透测试、压测与人工评审。

---

## 它能查什么

| 分类 | 组 | 内容 |
|---|---|---|
| 联调前自测 | S01–S16 | 接口契约、输入校验、边界值、业务逻辑、事务与并发幂等、异常处理、鉴权与越权、性能基线、日志与可观测、数据库变更、兼容性、代码质量、配置与环境、第三方依赖、交付物一致性、静态可判定缺陷 |
| 动态用例 | G01–G10 | 正常流冒烟、参数边界、非法输入与注入探测、幂等与重复提交、并发与竞态、鉴权越权、异常容错、事务一致性、分页排序聚合、性能基线（低并发探测） |
| 上线前安全 | A01–A18 | OWASP Top 10 (2021) 全覆盖 + 国内漏扫高频规则 + 金融业务专项：访问控制、加密、注入、不安全设计、配置、组件、认证、反序列化、日志监测、SSRF、XXE、文件上传下载、敏感信息、未授权访问、供应链 CVE、API 安全、金融业务、安全基线 |

共 **44 个检查组**，每组在规则库里都展开为「检查方法 / 危险模式与正反例 / 误报排除 / 修复建议」。

---

## 安装

```
/plugin marketplace add XuBobBob/java-qa-guard
/plugin install java-qa-guard@java-qa-guard

# 如遇网络问题，可下载至本地进行安装
/plugin marketplace add <本地插件目录的绝对路径>     # 例如 D:\codes\java-qa-guard
/plugin install java-qa-guard@java-qa-guard
```

`/help` 里能看到 `/qa-scan` 即安装成功。仓库根目录的 `.claude-plugin/marketplace.json` 已配置 `"source": "./"`，无需额外子目录。

---

## 快速开始

```
/qa-scan
```

插件会交互式询问（已给参数则跳过）：

1. 项目目录（可多个）
2. 当前分支与对比基准分支（用于确认分支提交变动）
3. 日期范围（筛选该分支上的提交）
4. 场景：`preflight` 联调前自测 / `security` 上线前安全审查 / `full` 全量（**注意：动态用例需要 Bash 调用 `scripts/http_probe.py` 通过 HTTP 请求服务端接口，而 Claude 在 auto mode 模式下 Bash 会被拒绝，需要执行动态用例请切换至 Manual 等手动确认模式。本轮优化后动态执行阶段只需 1 次 Bash，Manual 模式下也只需 1 次人工批准**）
5. 模式：`static` 静态审查（默认） / `dynamic` 静态 + 真实接口测试
6. 报告输出目录（默认桌面）

也可以直接带参数：

```
/qa-scan static preflight
/qa-scan dynamic full
```

### 两种模式

| | `static`（默认） | `dynamic` |
|---|---|---|
| 读码审查 44 组 | ✅ | ✅ |
| 发 HTTP 请求 | ❌ 不发 | ✅ 仅测试环境 |
| G01–G10 动态用例 | 只生成清单（`生成待执行`） | 真实执行并回收脱敏结果 |
| 需要的额外信息 | 无 | 启服务方式、base URL、token、测试账号等 |
| 环境依赖 | 只需要读文件权限 | 需要 Bash/Python、可访问的测试服务 |

**动态模式**会再问：由插件自动启服务、还是你已启动好只调接口；是否执行 G04/G05 共 5 条写用例；是否允许造数/清数/改库（默认不允许）；**token 原文及其对应的 header key 由你一并提供**（key 可能是 `x-access-token`、`x-auth-token`、`token`、`Authorization` 等任意值，插件不预设、不猜测、不改写），token 会**原样**注入该 header、不自动加 `Bearer ` 前缀，确保接口鉴权不被破坏。**这些确认都在阶段 1 一次性完成，agent 启动后不再打断你**；用例的 `method` 取自 Controller 注解（`@GetMapping` / `@PostMapping` 等），不会默认 GET，只读语义的 POST 也能正常触达。

**仅 token 这一项放宽**：token 是加密串，允许出现在执行用例的那**一次 Bash 工具调用参数**中；明文会进入本次会话的命令记录，由你自行承担并建议用后轮换。token 仍**禁止**写入文件、用例 JSON、报告、日志、最终终端回显，这些产物里一律掩码；禁止 `echo` token / `set -x` / 命令替换回显，调用结束不留副本。**密码、测试账号 ID、AK/SK、密钥等其它高危凭据保持原有规则不变**：不写文件、不写用例 JSON、不写报告、不写日志、不进回显，一律掩码，也不得出现在 Bash 调用参数中。

---

## 报告

- 位置：桌面（自动探测 `%USERPROFILE%\Desktop` / OneDrive 桌面 / `$HOME/Desktop`；找不到会询问或落到项目目录）。
- 文件名：`<项目名>-<场景>-<yyyyMMdd-HHmmss>.md` 与 `.html`，**两份内容来自同一份 findings**。
- HTML 内联样式与脚本、不引外部 CDN，支持按严重程度过滤、折叠、打印成 PDF，离线可打开。

报告 7 段结构：

1. 扫描信息（目录、分支、日期范围、场景、模式、实际扫描文件清单、降级说明）
2. 结论与门禁（`可联调 / 修复后联调 / 禁止上线 / 需补测`）
3. **问题清单**：位置、证据、可能导致的问题、严重程度、解决方案（完整可编译修复代码 + 改后校验）、复核状态、依据
4. 检查覆盖表：44 组逐组状态（通过 / 发现问题 / 未覆盖 / 不适用 / 未执行）
5. 动态用例 G01–G10 清单与执行状态
6. 待人工确认项
7. 附录（脱敏、误报排除、复现步骤、修复优先级）

**门禁规则**：存在任一「阻断 / 严重」→ 禁止上线；存在未覆盖或动态组未执行 → 结论为「需补测」。**未执行不等于通过**。

---

## 动态模式安全须知

- 只允许访问你在本次会话明确提供的测试环境地址；命中生产语义特征或云元数据地址时**立即终止动态部分**，不发任何请求。
- **仅 token**：允许出现在单次 Bash 调用参数中（token 原文 + 你一并提供的 header key，原样注入鉴权头），报告、用例清单、文件、最终回显里仍全部掩码；明文进入会话命令记录由你自行承担，建议用后轮换。任何脱敏规则都不得影响实际发出的鉴权头。
- **其它高危凭据不变**：密码、测试账号 ID、AK/SK、密钥等仍全程掩码，不进文件 / 用例 JSON / 报告 / 日志 / 最终回显 / Bash 调用参数。
- 默认只跑只读用例；G04/G05 共 **5** 条写/删/下单/转账类用例由**阶段 1 一次性确认**后才执行（用户拒绝则这 5 条标「未执行（用户未授权写操作）」）；确认已上移到主流程，agent 内不再打断。
- **造数/清数/改库默认禁止**，阶段 1 交互式询问；用户明确授权后仅测试环境、经 `http_probe.py` 受控 HTTP 用例执行（插件不直连 DB、不自动拼 SQL、不修改代码与配置），报告记录授权范围；未授权标「未执行（用户未授权造数/清数/改库）」，不等于通过。事务一致性默认只做只读核对；G10 只做低并发探测，**禁止压测**。
- 单请求超时、并发上限、总时长上限、连续 5xx 熔断由 `scripts/http_probe.py` 强制执行；`summary` 里的 `token_injected` / `auth_header` 可用于确认鉴权头是否成功注入（均不含明文）。
- 「自动启服务」会先把启动命令原样展示并获确认，且带健康检查与超时；插件**不会**替你编译、打包或部署。

---

## 自定义规则

规则库都在 `skills/qa-orchestrator/references/`：

- 团队内部若已有自己的 G1–G10 定义，直接替换 `dynamic-cases.md`，编排与报告结构不变。
- 增删检查项：编辑 `selftest-checklist.md`（S 组）或 `security-checklist.md`（A 组），保持 `组号-序号` 编号即可；覆盖表由 `report-spec.md` 维护，增删组时记得同步。
- 定级与门禁：`severity-rubric.md`；动态护栏：`env-guardrails.md`；报告字段：`report-spec.md`。
- 项目自身的编码规范（如 lombok、命名、分页、SQL 结果接收方式等）由插件运行时自动读取项目里的 `CLAUDE.md` / `AGENTS.md` 作为判定依据，**不硬编码在插件里**。

---

## 版本号维护

**唯一来源**：`.claude-plugin/plugin.json` 的 `version`。其余位置都不写死版本号：

- `marketplace.json` 不带 `metadata.version`（该字段可选，官方 marketplace 亦可不带；安装时以 `plugin.json` 为准）；
- `skills/qa-orchestrator/SKILL.md` 的 frontmatter 不带 `version`（官方只要求 `name` / `description`）；
- 报告页脚 `v{{PLUGIN_VERSION}}` 由编排流程读 `plugin.json` 后填入，Markdown 报告附录的「插件版本」同样取该值；
- `scripts/http_probe.py` 的 `User-Agent` 在运行时相对脚本自身路径读 `../.claude-plugin/plugin.json`，读不到兜底 `unknown`。

**升级步骤**：只改 `plugin.json` 一处 → `git add / commit / push` → 更新或重装 marketplace → `/reload-plugins`（缓存目录名与 `installed_plugins.json` 里的版本会跟着变）。无需同步任何其它文件，也没有构建或同步脚本。

自查（应只在 `plugin.json` 命中，其余为规则库里的业务字段名）：

```bash
grep -rn "1\.0\.0\|v1\.0\|/1\.0" .
```

> 不新建独立 `VERSION` / `version.json`：`plugin.json` 的 `version` 必须是 Claude Code 可直接读取的字面值，JSON 不支持变量引用，单独建文件只会多出第二处需要同步。

---

## 性能与上下文

**规则库按需加载**：`selftest-checklist.md`（348 行）与 `security-checklist.md`（384 行）**禁止整份 Read**；两个文件末尾都有「章节行号索引」，各 agent 只用 `Read(offset, limit)` 读自己负责的章节（例如契约 agent 合计约 5KB，比整份 32KB 少 6 倍），并设单 agent 文件读取预算（静态 ≤15 个、安全 ≤20 个）。先 Grep 批量筛危险模式，命中才 Read 取证。

**动态 agent 的轮次压缩（本轮核心）**：
- `contract-validator`：Grep 优先 + 文件读取预算 + 证据 ≤8 行；无问题组只输出 `Sxx: 通过` 一行。修复代码按《report-spec.md》验收标准给完整最小可编译片段。
- `dynamic-test-runner`：**全程 1 次 Bash、≤6 轮工具往返**；`dynamic-cases.md` 整份一次读（约 9KB，保留全部 50 条用例定义），`env-guardrails.md` 只读 §3/§5 两段，同批 3 个 Read 取代原来按 `## Gxx` 逐组 Grep+Read 的 20 轮；全部 G01–G10 用例一次提交；写用例（5 条）、造数授权、启服务命令、token + header key 全部在阶段 1 采齐，agent 内不使用 AskUserQuestion；健康检查由脚本内 `QA_HEALTH_PATH` 完成；注入自检失败不再整批重跑。
- **用例 method 按 Controller 注解走**：阶段 3 产出「接口方法清单」，禁止默认 GET；只读语义的 POST 显式标 `read_only_method`，脚本按业务写语义而非 HTTP 方法判定授权，修复「只读语义接口全部使用 POST，动态只读用例无法触达」类误报。
- `QA_TOTAL_TIMEOUT` 默认 180s 是一次提交全部 50 条用例的**调度预算**，不是压测时长；并发仍 ≤3、单接口 ≤5 次、连续 5xx 熔断、禁止压测。
- 用例结果：通过项按组折叠成一行，失败/未执行逐条列；`result_digest` 默认 ≤160 字（`QA_DIGEST_CHARS`）。

**修复代码的规格（重要）**：每条问题的「解决方案」按 `skills/qa-orchestrator/references/report-spec.md` 的验收标准写三层——**修复思路 + 最小可编译代码（通常 10–30 行，复杂问题分段）+ 改后校验**；禁止只写「用 RedisUtil.incr」「加唯一索引」这类概括，代码里的类名/方法名/字段名取自实际读到的源码。报告体积比原来略增是刻意取舍，目的是让你能直接复制修改。

**插件内分段压缩**（`references/context-budget.md`）：阶段 3 后主上下文只留摘要、不保留源码全文；agent 返回后立即压成一行一条的紧凑中间态；阶段 5/6 只读紧凑中间态、不重复复述报告；若仍出现 `400 input length too long`，按 R6 降级写**精简版 Markdown 报告**并如实标注，不声称完整报告已生成。**新增 R7 管轮次与调用次数**（1 次 Bash、≤6 轮、确认上移、注入自检不重跑），与 R1–R6 的体积压缩互补。

> 这是**插件内的减负**，不是 Claude Code 的 auto-compact —— auto-compact 是 CLI 内部机制，插件无法主动触发；两者互补，CLI 自带压缩仍照常工作。

**收尾 token 统计**：`hooks/hooks.json` 的 `Stop` hook 调用 `scripts/token_usage.py`，读会话 jsonl 的 `cost-state.modelUsage`，任务结束时打印「本次会话累计 Token：输入 / 输出 / 缓存读 / 缓存写 / 合计（按模型明细）」。口径是**会话累计值、含缓存读，不是本次任务的精确增量**；脚本只读、永不阻断。为避免噪音，hook 只在会话里出现过 `/qa-scan` 时打印；手动运行则强制打印：

```bash
python scripts/token_usage.py <transcript_path 或 session_id>
```

`hooks/hooks.json` 里用的是 `python`；若你的机器只有 `python3`，把该命令改成 `python3` 即可。hook 由 `hooks/hooks.json` 自动发现，`plugin.json` 无需声明。

---

## 目录结构

```
java-qa-guard/
├── .claude-plugin/plugin.json          # 插件清单
├── .claude-plugin/marketplace.json     # 独立仓库安装用（source: "./"）
├── commands/qa-scan.md                 # 统一入口
├── skills/qa-orchestrator/
│   ├── SKILL.md                        # 6 阶段编排
│   └── references/                     # 规则库 + context-budget.md
├── agents/                             # 5 个专职审查 agent
├── assets/report-template.html         # HTML 报告模板（离线）
├── scripts/
│   ├── http_probe.py                   # 动态用例执行器（纯标准库，含健康检查/只读 POST/造数授权）
│   └── token_usage.py                  # 收尾 token 统计（纯标准库）
├── hooks/hooks.json                    # Stop 事件打印 token 统计
├── README.md / LICENSE / .gitignore
```

---

## 常见问题

- **Bash / Agent 工具被权限模式拦截**：插件会降级为按目录扫描并标注「降级」，动态组标「未执行（执行环境不可用）」，绝不判通过。需要完整能力请切换权限模式后重跑；切换后动态执行也只需 1 次批准。
- **不是 git 仓库 / 分支信息不清**：可以让插件「按目录扫」，或手动粘贴本次变更文件清单，报告会写明变更集计算方式。
- **桌面路径找不到**：会询问自定义目录，或按兜底顺序写到项目目录 / 当前工作目录。
- **报告里为什么有「待人工确认」**：组件 CVE、网关统一鉴权、数据库约束等无法只靠仓库代码确认，报告会写清需要谁确认什么。

---

## 限制与免责

- 静态审查基于 AI 读码，**可能漏报或误报**；发布前仍应跑公司既定漏扫、SCA 与回归测试。
- 组件 CVE 只依据仓库里实际读到的依赖版本做静态判断，不编造漏洞编号；请以官方公告/SCA 结果为准。
- 动态用例是低并发自检，不是压测或渗透测试。
- 插件不修改被扫项目的任何代码或配置；数据库数据默认不改，仅在阶段 1 用户明确授权造数/清数/改库、仅测试环境、经受控 HTTP 用例时才变更，并写入报告；默认唯一写操作是生成报告文件。
- 仓库内不含任何凭据、真实账号或业务代码；`plugin.json` / `LICENSE` 的 author 为通用占位，**发布前请自行改成你的信息**。

---

## 许可

MIT，见 [LICENSE](LICENSE)。
