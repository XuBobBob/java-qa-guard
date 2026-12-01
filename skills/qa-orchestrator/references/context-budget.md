# 上下文预算与分段压缩（context-budget）

用途：解决 `/qa-scan` 收尾阶段出现 `API Error: 400 input length too long`。本文件定义**插件内的分段压缩/减负**规则，由 `SKILL.md` 阶段 3–6 与 `qa-scan.md` 共同执行。

> **重要边界**：这不是 Claude Code 的 auto-compact。auto-compact 是 CLI 内部机制，插件作为纯提示词资产**无法主动触发**。两者互补：本文件从源头减少进入单次 API 请求的内容量，CLI 自带的 autocompact 仍照常工作。

## 1. 为什么 400 会发生在收尾

主会话上下文里同时堆着：`qa-scan.md` 全文、`SKILL.md` 全文、阶段 3 读入的源码/配置片段、4–5 个 agent 的完整 findings 输出、`report-spec.md`、148 行 HTML 模板。阶段 5 逐条复核与阶段 6 生成双份报告时，模型要把**全部上述内容再进一次 API 请求**，单次请求超长。

## 2. 六条硬规则

### R1 规则库按需加载（禁止整份读）
- `selftest-checklist.md`（348 行/32KB）、`security-checklist.md`（384 行/33KB）**禁止整份 Read**；按文件末尾「章节行号索引」用 `Read(offset, limit)` 读自己负责的章节。
- `dynamic-cases.md`（约 180 行）只读通用约定 + 用例模板（`offset=1, limit=40`）与需要的 `## Gxx` 组；`env-guardrails.md` 只读 §3（`offset=25, limit=25`）。
- 每个 agent 单文件 `Read(limit=200)`，且有**总文件数预算**（静态 agent ≤15、security ≤20、dynamic 按需）。

### R2 阶段 3 之后：主上下文只留摘要
- 保留：`SCAN_CONTEXT` 摘要、变更集「路径清单 + 计数」、项目规范摘要（**≤800 字**）。
- **不把源码全文留在主上下文**；后续需要证据时让 agent 按路径自己 Read。
- agent 任务提示只给「路径 + 分组计数」，**不把完整变更集清单原文复制 5 份**。

### R3 阶段 4：agent 返回后立即压成紧凑中间态
- 每个 agent 返回后，主流程**立即**把 findings 规范化成一行一条的紧凑中间态：
  ```
  id|group|file:line|severity|title|confidence|status
  ```
  证据片段 **≤8 行**、修复示例 **≤5 行**；其余叙述性文字丢弃。
- **agent 的原始完整输出不再保留在主上下文里**。
- 无问题的组只保留 `组号: 通过` 一行。

### R4 阶段 5：只读紧凑中间态
- 复核 / 去重 / 定级全部基于 R3 的紧凑中间态；`severity-rubric.md` 按需读 1 次。
- **不重新读规则库全文、不重新读源码**；需要补证据时按 `文件:行号` 精确读那一段。

### R5 阶段 6：报告只加载一次、不重复复述
- 报告写入前只加载 `report-spec.md` + `report-template.html` 各 1 次。
- Markdown 与 HTML 从**同一份紧凑 findings** 渲染，**不把完整报告内容在上下文里复述两遍**；写入失败兜底时才回显。
- 覆盖表 44 组由紧凑状态汇总生成，不重新展开规则库。

### R6 超长应急（二次压缩）
若任一 API 调用返回 `input length too long` / `context` 超长 / 相关 `400` 错误：

1. **立即停止继续堆内容**；把 R3 的紧凑 findings 再压成「每等级计数 + Top N 问题（只留标题与文件:行号） + 未覆盖组列表」。
2. 先写一份**精简版 Markdown 报告**，必须含：结论与门禁、Top N 问题、44 组覆盖表状态、待人工确认项。
3. HTML 标 `未执行（上下文超长）`，并在两份报告里注明「本次为精简版，完整证据与修复示例因上下文超长未展开」。
4. **绝不声称完整报告已生成**；收尾回显写明压缩次数与报告是否为精简版。
5. 若精简版仍写不进去，按 `SKILL.md` 阶段 6 的兜底顺序换目录，仍失败则回显 Markdown 内容。

## 3. 收尾回显补充

`qa-scan.md` 收尾摘要增加：「如发生上下文压缩，写明压缩次数与报告是否为精简版」。

## 4. 与其它文件的关系

| 文件 | 落点 |
|---|---|
| `SKILL.md` | 阶段 3 / 4 / 5 / 6 引用 R1–R6，agent 任务提示约束、映射表按行范围 |
| `qa-scan.md` | 任务提示约束、收尾回显压缩说明 |
| `agents/*.md` | R1 的具体 `offset/limit`、读取预算、紧凑输出 |
| `report-spec.md` | 紧凑中间态字段与精简版报告兜底 |
| `README.md` | 「性能与上下文」小节说明这是插件内压缩、不是 CLI autocompact |
