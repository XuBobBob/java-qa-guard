---
name: qa-orchestrator
description: 当执行 /qa-scan 做 Java 服务端联调前自测或上线前安全审查、需要按 44 个检查组编排并行 agent、或需要生成桌面 Markdown + HTML 双份扫描报告时使用。定义六阶段流程、交互式范围采集、变更集计算、findings 结构、严重程度门禁与报告生成。
---

# 交付质量扫描编排（qa-orchestrator）

把一次扫描拆成 6 个阶段。每个阶段都必须产生可写进报告的产物；任何阶段失败都要在报告里标注「未覆盖 / 未执行 + 原因」，**绝不把未执行当成通过**。

## 全局约定

- `SCAN_HOME`：插件根目录绝对路径，由入口命令解析 `${CLAUDE_PLUGIN_ROOT}` 得到。所有规则库路径写成 `<SCAN_HOME>/skills/qa-orchestrator/references/xxx.md`，用 Read 工具按需加载；**不要一次性把全部规则库读进上下文**。
- **上下文预算硬约束**：全程遵守 `<SCAN_HOME>/skills/qa-orchestrator/references/context-budget.md`（R1–R7）。两大规则库 `selftest-checklist.md` / `security-checklist.md` **禁止整份 Read**，按各文件末尾「章节行号索引」用 `Read(offset, limit)` 只读负责章节；收尾超长时按 R6 降级精简版报告；动态执行按 R7 遵守 1 次 Bash 与 ≤6 轮往返。
- 三种场景：`preflight`（联调前自测 → S01–S16 + G1–G10 清单）、`security`（上线前安全审查 → A01–A18 + S07/S09 安全部分）、`full`（全部 44 组）。
- 两种模式：`static`（默认，纯读码 + 由主流程生成 G1–G10 动态用例清单，不发请求）、`dynamic`（静态全部 + `dynamic-test-runner` 一次执行 G1–G10）；**dynamic 模式主流程不再生成第二份用例清单**，报告第 5 段直接取 agent 返回的紧凑清单。
- 44 组编号：`S01–S16`（自测）、`G01–G10`（动态用例）、`A01–A18`（安全）。覆盖表必须逐组列出，状态只能是：`通过` / `发现问题` / `未覆盖` / `不适用` / `未执行（原因）`。
- 所有面向用户的文字、报告内容用中文；代码标识符、CWE/OWASP 编号、命令保持原文。
- **token**：允许出现在 dynamic 模式**单次 Bash 调用参数**中（见 `env-guardrails.md` §3.1），但在报告、用例 JSON、文件、日志、最终终端回显中一律掩码；**掩码不得作用于实际发出的鉴权头**。
- **其它高危凭据**（密码、测试账号 ID、AK/SK、密钥、手机号、身份证、银行卡等）**保持现状不变**：不写文件、不写用例 JSON、不写报告、不写日志、不进最终终端回显、不进 Bash 调用参数，一律掩码。

## 阶段 1：交互式采集

用 AskUserQuestion 分批询问（每批 ≤4 问；`static` 为 2 批、`dynamic` 为 3 批），命令参数里已给出的项跳过并在报告注明「来自命令参数」。工具不可用时降级为文本逐项询问，逐项确认后再继续。**所有需要用户决定的动态配置项（含写用例授权、造数授权、启服务命令、token + header key）必须在阶段 1 一次性采齐；agent 启动后不得再打断用户。**

**第 1 批（必问）**
1. 项目目录（可多个；支持「其他」自由输入绝对路径，需确认为本机路径且非生产代码库副本）
2. 当前分支 + 对比基准分支（用于确认分支提交变动，例如 `feature/xxx` 对比 `master`）
3. 日期范围（起止日期，用于筛选该分支上的提交；可填「不限」）
4. 场景：`preflight` / `security` / `full`

**第 2 批**
5. 模式：`static` / `dynamic`
6. 报告输出目录（默认桌面；可自定义）
7. 是否有本次改动说明 / 接口文档 / 需求单（可选，自由输入路径）
8. 是否要额外关注某些文件或排除目录（可选）

**动态模式追加（第 3 批，每批 ≤4 问，可分两小批）**
9. 服务方式：`插件自动启服务` / `用户已启动，只调接口`
10. 测试环境 base URL（必须是测试环境；命中生产特征直接拒绝并终止动态部分）
11. 启动命令、端口、健康检查路径、启动超时（仅「自动启服务」；启动命令须原样展示并获确认）
12. **token 原文 + 该 token 对应的 header key**（用户一并提供，作为一组一次性采集）：header key 可能是 `x-access-token`、`x-auth-token`、`token`、`Authorization` 等任意值，插件**不预设、不猜测、不改写**；默认**原样注入、不自动加 `Bearer ` 前缀**，仅用户明确要求时才加。索取 token 时提示一次「明文会出现在本次会话命令记录中，由你自行承担，建议用后轮换」。
13. 密码、测试账号 ID 等其它高危凭据（如该场景需要）：**仍按现状逐项询问并严格脱敏**，不写文件/用例 JSON/报告/日志/最终回显，也不得出现在 Bash 调用参数中。
14. **写用例授权**：一次确认「是否执行 G04/G05 共 **5** 条写用例（幂等/并发，并发 ≤3）」，结果记为 `allow_mutating`；用户拒绝则这 5 条标「未执行（用户未授权写操作）」。**不再逐条询问，也不在 agent 内询问**。
15. **造数/清数/改库授权**：一次询问「是否允许造数 / 清数 / 改库（**仅测试环境**）？」，默认**不允许**；选允许时再采集操作范围（`data_ops_scope`）与执行方式（用户提供测试环境受控 HTTP 接口）。结果记为 `allow_data_ops`。**插件不直连 DB、不自动拼 SQL、不修改被扫项目代码与配置**；未授权的相关用例标「未执行（用户未授权造数/清数/改库）」。

采集结果整理成 `SCAN_CONTEXT`（项目目录列表、分支、日期范围、场景、模式、动态配置，含 `allow_mutating`、`allow_data_ops`、`data_ops_scope`、健康检查路径），阶段 2–6 全程复用，并写入报告「扫描信息」与附录（含两项授权结论）。

## 阶段 2：变更集计算

在项目目录下用 `Bash(git:*)`（只读子命令）：

```bash
git -C <项目目录> rev-parse --abbrev-ref HEAD
git -C <项目目录> diff --name-only <基准分支>...<当前分支>
git -C <项目目录> log --since=<起始日期> --until=<结束日期> --pretty=format: --name-only
```

- 结果取「分支差异」与「日期范围内提交文件」的**并集**，再按用户指定的包含/排除目录过滤，只保留源码与配置相关文件（`.java/.xml/.yml/.yaml/.properties/.sql/.json/.md`）。
- 报告「实际扫描文件清单」必须列出最终文件集合；数量过多时列前 N 个并写明总数。
- **降级**：Bash/git 不可用、不是 git 仓库、或用户选择「按目录扫」时 → 用 Glob 列出目录下的源码文件，结合用户给出的日期范围/改动说明筛选，标注「变更集降级：未使用 git，按目录扫描」，并让用户确认文件清单。
- 变更集为空时不要直接结束：询问用户是否改为指定文件/目录扫描；仍为空则报告「无可扫描文件」并终止，不生成空结论报告。

## 阶段 3：上下文加载

按需读取（不必全量读入，优先与变更集相关的文件）：

- 项目根与被扫模块下的 `CLAUDE.md` / `AGENTS.md` / `.claude/rules/**`（项目规范）
- `pom.xml` / `build.gradle`（框架版本、依赖、Java 版本）
- Controller / DTO / VO / Service / Manager / Mapper 接口与 `mapper/**/*.xml`
- `application*.yml` / `bootstrap.yml` / Nacos 配置导出 / SQL 变更脚本
- 已有的接口文档、错误码表、Swagger 注解、枚举类、全局异常处理器、拦截器/过滤器、安全配置

**规范优先级**：项目 `CLAUDE.md` / `AGENTS.md` 的明确要求 > 插件规则库的通用建议。二者冲突时按项目规范判定，并在该条 finding 的「参考依据」里写明来源。规则库里的公司特化示例（如禁止内存分页、要求 `@Data`/`@Slf4j`、外部字典建枚举、SQL 结果用对象接、禁止拼音命名）只有在项目规范确实写了时才作为判错依据。

**阶段 3 结束时的压缩（context-budget R2）**：主上下文只保留 `SCAN_CONTEXT` 摘要、变更集「路径清单 + 计数」、项目规范摘要（**≤800 字**）；**不把源码全文留在主上下文**，后续需要证据时让 agent 按路径自己 Read。

**dynamic 模式额外产出唯一一份「接口方法清单」**：用 Grep 批量搜 `@GetMapping|@PostMapping|@PutMapping|@DeleteMapping|@RequestMapping` + 对应方法签名，整理成 `path -> method` 映射（≤30 行，含注解依据），随任务提示交给 `dynamic-test-runner`。用例的 `method` 必须取自这份清单，**禁止默认 GET、禁止凭接口名猜方法**；只读语义的 POST 明确标注。主流程与静态 agent 都**不得再生成第二份 G01–G10 用例清单**。

## 阶段 4：分维度并行扫描

**按场景决定启动哪些 agent**（这决定报告里各组是「通过/发现问题」还是「不适用（场景未包含）」）：

| 场景 | 启动的 agent | 覆盖组 |
|---|---|---|
| `preflight` | contract-validator、business-transaction-auditor、quality-performance-auditor、security-auditor（**轻量模式**：只查 S07/S09，改加载 `selftest-checklist.md` 对应章节，不加载 `security-checklist.md`） | S01–S16 全覆盖 + **（仅 `static` 模式）** G01–G10 生成清单；`dynamic` 模式 G 组由 `dynamic-test-runner` 一次执行，主流程不重复生成 |
| `security` | security-auditor（全量 A01–A18 + S07/S09） | A01–A18；其余 S/G 组标 `不适用（场景未包含）` |
| `full` | 4 个静态 agent 全量 | 44 组全覆盖 |

`dynamic` 模式在上述基础上再加 `dynamic-test-runner`（G01–G10 真实执行，**全程 1 次 Bash、≤6 轮工具往返**）；`static` 模式不启动它，G 组由主流程按 `dynamic-cases.md` 生成清单并标 `生成待执行`。**dynamic 模式主流程只产出一份接口方法清单，不重复生成 50 条用例清单**。

用 Agent 工具**并行**启动上述 agent。每个 agent 的任务提示里必须包含：`SCAN_HOME` 绝对路径、场景、模式、**变更集「路径 + 分组计数」（不复制完整清单原文）**、项目规范摘要（≤800 字）、输出格式要求，以及约束：**静态 agent** 只读、不写文件、不改代码、按 `context-budget.md` R1 用 `Read(offset, limit)` 读自己那几个章节且有文件读取预算；**动态 agent** 的任务提示必须携带「接口方法清单」+ `SCAN_CONTEXT` 动态配置 + `allow_mutating` + `allow_data_ops`/`data_ops_scope`，并遵守 `context-budget.md` R7：**单次 Bash、≤6 轮工具往返、不按 Gxx 分组循环、不使用 AskUserQuestion、注入自检不整批重跑**；不修改被扫项目的**代码与配置**（数据库数据仅在 `allow_data_ops=true` 且仅测试环境、经受控 HTTP 用例变更），允许按 `env-guardrails.md` §3.1 在单次 Bash 调用参数中携带 **token 原文**与用户一并提供、原样使用的 header key（不得因护栏把 `QA_TOKEN` 留空或改写 header key，否则鉴权失效），**其它凭据仍按原规则严格脱敏**；允许向测试环境发受控请求。

| Agent | 负责组 | 规则加载（32KB 级大文件按行范围；9KB 级小文件整份读） |
|---|---|---|
| `contract-validator` | S01–S03、S11、S15 | `selftest-checklist.md` 的 `offset=14/49/70/238/315`（见该文件末尾索引） |
| `business-transaction-auditor` | S04–S06、S10、S14 | `selftest-checklist.md` 的 `offset=89/112/137/217/296` |
| `security-auditor` | A01–A18、S07/S09 安全部分 | `security-checklist.md` 分两批 `offset=14 limit=202`、`offset=216 limit=169`；preflight 轻量模式改读 `selftest-checklist.md` 的 S07/S09 |
| `quality-performance-auditor` | S08、S12、S13、S16 | `selftest-checklist.md` 的 `offset=177/256/277/331` |
| `dynamic-test-runner`（仅 dynamic） | G01–G10 | 同批 3 个固定 Read：`dynamic-cases.md` **整份**（约 9KB，含全部 50 条用例定义）、`env-guardrails.md offset=25 limit=25`（§3）、`offset=59 limit=39`（§5 + stdin/stdout 契约）；**禁止按 `## Gxx` 逐组 Grep/Read** |

**统一 findings 结构**（每个 agent 必须按此输出，字段定义见 `report-spec.md`）：

```
id | group | title | file | line | evidence | risk | severity | suggestion | confidence | reference | status
```

- `evidence` 必须是实际读到的代码片段 + `文件:行号`，没有代码证据的猜测不要输出（置信度自然低）。
- `severity` 先由 agent 给建议值，最终由阶段 5 复核定级；`confidence` 为 0–100。
- **静态模式**不启动 `dynamic-test-runner`，改由编排主流程按 `dynamic-cases.md` 生成用例清单，每条状态标为「生成待执行」，报告里说明「静态模式未实际执行」；**动态模式**主流程只产出接口方法清单，报告第 5 段直接取 `dynamic-test-runner` 返回的紧凑清单渲染，不重新展开生成。
- Agent 失败/超时：该组标「未覆盖（Agent 失败 + 原因）」，用主流程按对应章节行范围轻量补查，绝不假装完成。
- **阶段 4 压缩（context-budget R3）**：每个 agent 返回后**立即**把 findings 规范化成紧凑中间态，一行一条：`id|group|file:line|severity|title|confidence|status`，证据片段 ≤8 行；同时保留一张 **`id → 完整 suggestion 原文`** 映射（含修复代码与改后校验），供阶段 6 渲染。紧凑态里的 `suggestion` 只留首行摘要用于复核/去重，**完整修复代码不得从摘要复述**。叙述性文字、重复分析、超长证据**不再保留在主上下文**。无问题的组只留 `组号: 通过` 一行。**dynamic agent 返回的紧凑用例清单直接渲染进报告第 5 段，不重新展开生成**。

## 阶段 5：汇总与复核

**只读紧凑中间态**（context-budget R4）；`severity-rubric.md` 按需读 1 次；**不重新读规则库全文、不重新读源码**，需要补证据时按 `文件:行号` 精确读那一段。

1. **合并去重**：同一 `文件:行号` + 同一根因的多条合并，保留最完整描述与最高等级。
2. **逐条复核**（对每条 finding 都要做，不能只做抽样）：
   - 是否有真实代码证据？纯风格猜测、编译器/IDE 能查出的语法问题、与本次变更无关的既有问题 → 剔除；
   - 是否属于规则库该组写明的「误报排除」情形；
   - `confidence < 80` 的条目降级为「待人工确认」，不进入问题清单主表；
   - 项目规范已明确允许/豁免的写法 → 剔除并说明。
3. **定级**：按 `severity-rubric.md` 定 `阻断 / 严重 / 中 / 低 / 提示`，给出「可能导致的问题」的具体场景（谁能触发、造成什么后果）；解决方案按 `report-spec.md`「解决方案验收标准」写**完整最小可编译修复代码**（修复思路 + 代码 + 改后校验），禁止只写一句概括或伪代码。
4. **门禁结论**：`可联调 / 修复后联调 / 禁止上线`；存在任一 `阻断` 或 `严重` → `禁止上线`。
5. **脱敏**：扫描所有写入报告/用例清单/终端回显的字段，把 token、密码、账号 ID、手机号、身份证、密钥、内网地址按 `report-spec.md` 规则掩码；**此步骤只作用于输出产物，绝不改写已发出的鉴权头**（见 `env-guardrails.md` §3.1）。

## 阶段 6：生成双份报告

**报告写入前只加载 `report-spec.md` + `assets/report-template.html` 各 1 次**（context-budget R5）；Markdown 与 HTML 从同一份紧凑 findings 渲染，**不把完整报告内容在上下文里复述两遍**；覆盖表 44 组由紧凑状态汇总生成，不重新展开规则库。

1. 按 `report-spec.md` 的 7 段结构组织内容；覆盖表必须含全部 44 组及状态。第 3 段每条问题的 `suggestion` **从阶段 4 保留的 `id → 完整 suggestion 原文` 映射取完整修复代码**，不得从紧凑摘要复述；代码围栏与 HTML 转义按 `report-spec.md` 执行。
2. 桌面路径探测顺序：`%USERPROFILE%\Desktop` → `%USERPROFILE%\OneDrive\Desktop` / `OneDrive - */Desktop` → `$HOME/Desktop` → 用户自定义目录；用 Glob 验证目录存在。
3. 文件名：`<项目名>-<场景>-<yyyyMMdd-HHmmss>.md` 与 `.html`（同名不同扩展名）。
4. **读取插件版本**：用 Read 读 `<SCAN_HOME>/.claude-plugin/plugin.json` 的 `version` 字段，作为 `PLUGIN_VERSION`；`{{PLUGIN_VERSION}}` 占位符与 Markdown 报告附录第 7 段的「插件版本」都取这个值，**禁止写死版本号**。读不到时用 `unknown` 并在附录注明。
5. 用 Write 工具分别写两份，**内容必须来自同一份 findings**：Markdown 按 `report-spec.md` 模板；HTML 以 `assets/report-template.html` 为骨架，替换占位符（含 `{{PLUGIN_VERSION}}`），内联 CSS/JS、不引外部 CDN、支持按等级过滤与折叠、可打印；替换后检查模板无残留 `{{...}}`。
6. **超长应急（context-budget R6）**：若任一 API 调用返回 `input length too long` / `context` 超长 / 相关 `400` 错误 → 停止堆内容，把紧凑 findings 再压成「每等级计数 + Top N 问题（标题 + 文件:行号） + 未覆盖组列表」，先写**精简版 Markdown 报告**（结论与门禁、Top N、44 组覆盖表状态、待人工确认项），HTML 标 `未执行（上下文超长）`；两份都注明「本次为精简版，完整证据与修复代码因上下文超长未展开；如需完整代码请重新执行扫描」，**绝不声称完整报告已生成**，回显写明压缩次数与报告是否为精简版。
7. **写入失败兜底**：改用用户自定义目录 → 项目根目录 → 当前工作目录；仍失败则把完整 Markdown 报告内容回显到终端并明确告知「报告未能写入桌面」。
8. 终端只回显摘要：两份路径、门禁结论、各等级数量、待人工确认数量、未覆盖/未执行组数、**压缩次数与报告是否为精简版**。token 消耗由 `hooks/hooks.json` 的 `Stop` hook 自动打印，本阶段不重复打印；hook 未生效时可手动运行 `python <SCAN_HOME>/scripts/token_usage.py <transcript_path>`。

## 失败与降级速查

| 情况 | 处理 |
|---|---|
| git / Bash 不可用 | 按目录 + 日期范围 + 用户确认清单扫描，报告标注降级 |
| Agent 不可用或超时 | 主流程按对应规则库轻量补查，标注「未覆盖（原因）」；不得标通过 |
| 项目 `CLAUDE.md` 不存在 | 只用通用规则库，报告注明「未发现项目规范文件」 |
| 动态服务不可达 / 健康检查失败 | 动态组整体标「未执行（原因）」，静态结论照常输出 |
| 凭据缺失且用户拒绝提供 | 相关用例标「未执行（凭据缺失）」 |
| 用户已提供 token + header key 但注入失败 | **不再重跑**，按 §6 标「未执行（token 注入失败）」并列入待人工确认，不得标「凭据缺失」或「通过」 |
| 生产地址特征命中 | 立即终止动态部分并写入报告，不发起任何请求 |
| 桌面目录不存在 | 询问自定义目录，或按兜底顺序写入 |
| HTML 生成失败 | Markdown 必须生成；报告注明 HTML 失败原因 |
| 上下文超长（`input length too long` / 400） | 按 `context-budget.md` R6 二次压缩，写精简版 Markdown，HTML 标「未执行（上下文超长）」，回显压缩次数，绝不声称完整报告已生成 |
| Stop hook 未生效 | 手动运行 `python <SCAN_HOME>/scripts/token_usage.py <transcript_path>` 查看 token 统计 |

## 禁止项

不编译、不打包、不部署、不修改被扫项目**代码与配置**；造数/清数/改库**默认禁止**，仅在阶段 1 用户明确授权、仅测试环境、经 `http_probe.py` 受控 HTTP 用例执行（插件不直连 DB、不自动拼 SQL）；**不把凭据写入任何持久化位置**（Bash 调用参数不是持久化位置，且**仅 token** 按 §3.1 有此例外，密码等其它高危凭据仍严格掩码）；不在静态模式发请求、不把「未执行」写成「通过」、不因「无问题」而省略覆盖表；**dynamic 模式不重复生成 G 组清单、动态执行不超过 1 次 Bash、不超过 6 轮工具往返**。
