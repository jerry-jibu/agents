# Feature 交付工作流（Feature Delivery Workflow）

> 适用范围：任意软件项目的新功能、协议切片与架构演进。缺陷与回归走 [bugfix-workflow.md](bugfix-workflow.md)，两套流程共享 `git worktree` 隔离纪律、分层门禁与 Issue 枢纽规范。
> 技能映射（**直写技能名**；上游 [mattpocock/skills](https://github.com/mattpocock/skills) 或 [elephant-goldfish-model](https://github.com/google/elephant-goldfish-model) 改名时，请全局替换本文件中的技能引用并重跑 `hack/doctor.sh`）：
> [`/grill-with-docs` 或 `/egm-brainstorm`](#阶段-1需求澄清与架构对齐) → [`/egm-draft`](#阶段-2详细设计与盲审门禁egm-draft--egm-review) → [`/egm-review`](#阶段-2详细设计与盲审门禁egm-draft--egm-review)（含 `/egm-resolve`）→ [`/to-spec`](#阶段-3规格锁定与-dag-拆票to-spec--to-tickets) → [`/to-tickets`](#阶段-3规格锁定与-dag-拆票to-spec--to-tickets) → [`/implement-spec` / `/implement`](#阶段-4git-worktree-并行实施implement-spec--implement--tdd)（内驱 `/tdd`）→ [`/pr`](#阶段-6pr漂移审计契约固化与外部评审) → [`/wave-closeout`](#阶段-6pr漂移审计契约固化与外部评审)（驱动 `/egm-drift-report` + `/egm-bootstrap`）→ **外部/跨模型 PR Review**（无外部评审时回退 [`/code-review`](#阶段-6pr漂移审计契约固化与外部评审)）。
> Agent 入口：`/feature-dev` —— 用 `{{DEV_STATUS_CMD}}` 判定当前阶段，每次只执行一个阶段并写记录（记录格式见核心铁律「阶段记录」）。
> 配套文档：[issue-tracker.md](issue-tracker.md)（`gh` 与原生 `blocked_by` 约定）、[triage-labels.md](triage-labels.md)（标签词汇）——**由 [`/setup-matt-pocock-skills`](#前置条件) 在目标项目初始化产生，本 repo 不 track 这些中间产物**。

## 前置条件

> **目标项目需先执行 `/setup-matt-pocock-skills` 初始化**，产生 `issue-tracker.md`、
> `triage-labels.md`、`GLOSSARY.md` / `CONTEXT.md` 等配套文档。本模板只引用不携带这些产物——
> 初始化产物属于目标项目，不属于本 repo。

## 项目占位符（套用时逐项替换）

| 占位符 | 含义 | 示例 |
|---|---|---|
| `{{BUILD_CMD}}` | 构建/编译命令 | `go build ./...`、`pnpm build`、`cargo build` |
| `{{TEST_CMD}}` | 全量测试命令 | `go test -race ./...`、`pnpm test`、`pytest` |
| `{{VERIFY_CMD}}` | 综合静态 lint + 测试基线命令 | `make verify`、`pnpm lint && pnpm test` |
| `{{DOCS_GATE}}` | 文档门禁命令（如有） | `make docs-check` |
| `{{RISKY_PATHS}}` | 触碰即需端到端门禁的高危路径清单 | 核心服务/协议层/部署脚本/迁移路径 |
| `{{E2E_GATE}}` | 测试环境或隔离容器端到端冒烟步骤 | 隔离容器集成测试 + healthz + 收敛观察 |
| `{{SHARED_ENV_WARNING}}` | 共享测试环境的破坏性操作红线 | 重启/清理数据目录/重装/全量压测需维护者决策 |
| `{{DEV_STATUS_CMD}}` | 阶段定位命令 | `make dev-status ISSUE=<N>` 或 `python3 ~/.agents/skills/feature-dev/scripts/dev_status.py --issue <N>` |
| `{{PR_READY_CMD}}` | `gh pr ready` 前的机械闸门命令 | `make pr-ready PR=<N>` 或 `python3 ~/.agents/skills/feature-dev/scripts/pr_ready.py --pr <N>` |

---

## 核心铁律

| 铁律 | 内容 |
|---|---|
| **GitHub Issue + Native DAG 为唯一实时权威** | 一切决策、状态与阻塞关系以 GitHub Issue 及原生 `blocked_by` 依赖边为准（`issue_dependencies_summary.blocked_by == 0` 才可认领）。**严禁**在每张票的 PR 中顺手编辑同一份共享 plan doc 造成并行合并冲突；若维护人读汇总/Wave 视图，仅在 **Wave 合并节点**由协调者统一更新。 |
| **阶段记录（有迹可循）** | 每个阶段结束，在 Issue 上发一条以 `[feature-dev stage N done]` 开头的评论（N = 1..5，对应阶段 1–5），附关键产出；操作者接受未做的阶段时写 `[feature-dev stage N done] waived — <原因>`。阶段 6 第 3–4 步由 `/wave-closeout` 在 PR 上发 `[wave-closeout done]`。`{{DEV_STATUS_CMD}}` 据此判定当前阶段并给出下一步。 |
| **强制 `git worktree` 物理隔离** | **严禁**多个 Agent 或开发者在主工作树中共享目录并行改代码或切分支。主工作树保持干净在 `main`（或由协调者专用于集成支路合入）；每张票必须在独立 worktree 中开发（`.worktrees/issue-<N>-<slug>`），合并后必须清理 worktree（`git worktree remove`）。 |
| **Detailed Design + EGM Stage 9 先于编码** | 仅有高层 PRD/Proposal 不得直接开工写代码，必须补齐落到文件写允许清单、接口/数据结构签名、边界不变量与测试名录的 Detailed Design，并通过全新上下文 Goldfish 的 **`/egm-review` Stage 9（Implementation Readiness）** 零决策审计至 `Approved`。 |
| **先本地低成本门禁，后隔离/远端联调** | 每次实施切片先通过本地静态 lint 与单测/集成测试（`{{VERIFY_CMD}}`），触碰 `{{RISKY_PATHS}}` 再进隔离容器或测试环境执行 `{{E2E_GATE}}`。 |
| **禁止破坏共享环境与基线红线** | 共享测试环境上的重启、清空、重装或破坏性压测（`{{SHARED_ENV_WARNING}}`）**必须先在 Issue 内声明影响面并等待维护者决策**，Agent 不得自主执行。 |
| **PR + 漂移审计 + 契约固化闭环** | 按每个 Feature 或 **Wave 一个独立 PR 合入 `main`**（关联 `Part of #<SPEC>; Closes #<tickets>`），触发 CI 后立即运行 `/wave-closeout`（设计-代码漂移审计 + 模块 `README.md` Peanuts & Hay 契约固化，结论回填 PR），通过 `{{PR_READY_CMD}}` 后再交 **外部/跨模型 PR Review**（无外部评审时回退 `/code-review`）。 |

---

## 全流程总览

```text
[实现前：消灭模糊设计与猜测式编码]
  阶段 1: 需求与架构对齐      /grill-with-docs (GLOSSARY/CONTEXT + ADR) 或 /egm-brainstorm
             │
  阶段 2: Detailed Design     /egm-draft (docs/designs/<slug>.md, 不写实现代码)
         + Goldfish 盲审门禁   └─→ /egm-review (全流程 Stage 5–9；冻结设计按 Wave 跑 Stage 9)
             │
  阶段 3: 规格锁定与 DAG 拆票  /to-spec (父 SPEC issue) → /to-tickets (原生 blocked_by 边)

[实现中：基于 git worktree 的受控并行交付]
  阶段 4: worktree 并行实施    小型特性(1–2票): 单 worktree 分支 feat/issue-<N>-<slug> 直提 PR
                              多票 DAG (3+票): /implement-spec (按 Wave 集成支路 → Per-Wave PR)
                              └─ 每个 Frontier 票独占 .worktrees/issue-<N>-<slug> + /tdd 红→绿
             │
  阶段 5: 分层门禁验证        {{VERIFY_CMD}} ({{BUILD_CMD}} / {{TEST_CMD}} / {{DOCS_GATE}})
                              → 触碰 {{RISKY_PATHS}} 时执行 {{E2E_GATE}}

[实现后：PR + EGM 漂移/契约闭环 + 外部独立评审]
  阶段 6: PR 与契约闭环       /pr 开 Draft PR（立即启动 CI）→ /wave-closeout (漂移审计 + README 契约)
                              → 结论回填 PR、推送 → {{PR_READY_CMD}} → 标 Ready 交外部评审或 /code-review
             │
  阶段 7: Comments 闭环与合入 修复 Review Comments（Required/Critical 补永久回归）并同步契约 README
                              → CI 全绿合入 main（关闭本批工单、解锁下一批 blocked_by）→ 全票收口 SPEC
```

---

## 阶段 1：需求澄清与架构对齐

根据输入成熟度二选一（已冻结项目级主设计时可跳过本阶段，直接进入阶段 2 快路径）：

- **路径 A（领域约束强）**：先将动机与候选思路落盘（如 `docs/proposals/NNN-<slug>-proposal.md`，如项目采用提案目录），运行 `/grill-with-docs`，将新领域术语写入 `GLOSSARY.md` / `CONTEXT.md`，不可逆架构决策沉淀为 `docs/adr/NNNN-<slug>.md`。
- **路径 B（探索性概念）**：运行 `/egm-brainstorm`，通过多轮开放式澄清与多视角 Goldfish 盲审收敛出 `concepts_brief.md`（含异议与用户裁决记录）。

结束时在 Issue 发布 `[feature-dev stage 1 done] <已敲定的范围、ADR/brief 链接>`。

---

## 阶段 2：详细设计与盲审门禁（`/egm-draft` + `/egm-review`）

这是消灭「实现者临场猜接口/猜文件边界/重复造轮子」的核心关卡：

1. **全新 Feature（完整流程）**：
   - 运行 `/egm-draft`，依据阶段 1 产出逐节构建设计文档（`docs/designs/<slug>.md` 或项目约定设计路径），覆盖：Overview & Goals、Technical Plan、Alternatives Considered、CUJs、以及 `## Detailed Implementation Plan`（逐文件写允许清单、精确接口/数据结构签名、不变量与 Verification Plan，**禁止夹带实现代码**）。
   - 运行 `/egm-review` 完整 5 阶段（Stage 5 Zoom Out → Stage 6 Comprehension → Stage 7 Design Critic → Stage 8 Intermediate Zoom Out → Stage 9 Implementation Readiness），经 `/egm-resolve` 消化全部 `Blocker` / `Major` 发现，状态翻 `Status: Approved` / `文档状态: Approved`。
2. **已冻结高层设计快路径（按 Wave 补充 Detailed Design）**：
   - 当整体架构已冻结在主设计文档且工单按 Wave 推进时，**按当前 Wave 编写轻量 Detailed Implementation Design**，重点锁定：
     - **跨 Worktree 零重叠文件写允许清单（Disjoint File Ownership Matrix）**，从结构上消灭合入冲突；
     - 精确接口签名、数据布局与边界条件（满足 Zero-Decision Rule）；
     - 可直接执行的分层测试清单（Happy Path + Edge Cases）。
   - 对该文档以 `implementation` 预设跑 **`/egm-review` Stage 9**（并行派发 `egm-implementation-readiness`、`egm-codebase-details`、`egm-style`），修复全部有效 `Blocker` / `Major` 后方可启动编码。

结束时确认设计文档状态为 `Approved` 并记录 `[feature-dev stage 2 done] <design doc 路径与评审结论>`。

---

## 阶段 3：规格锁定与 DAG 拆票（`/to-spec` → `/to-tickets`）

- 执行 `/to-spec` 发布或更新父级 `SPEC:` Issue（含 Problem Statement / Solution / User Stories / Implementation Decisions / Testing Seams / Out of Scope）。
- 执行 `/to-tickets` 按 **tracer-bullet 纵切**拆分可执行工单：
  - 每张票打通窄路径、独立可验证、单上下文窗口可完成；正文顶部声明 `Part of #<SPEC>`，打标 `ready-for-agent`；
  - 用 GitHub **native issue dependencies**（`POST repos/<owner>/<repo>/issues/<child>/dependencies/blocked_by -F issue_id=<blocker-db-id>`）建立 DAG；严禁以正文文本替代原生依赖边；
  - 无前置依赖的票即 **frontier**。单票特性直接记录 `[feature-dev stage 3 done] single-ticket`。

---

## 阶段 4：`git worktree` 并行实施（`/implement-spec` / `/implement` + `/tdd`）

### 4.1 交付拓扑分流
- **小型独立 Feature（1–2 张票）**：单 worktree 分支 `feat/issue-<N>-<slug>` 基于 `main` 开发，门禁与评审通过后直接 PR 合入 `main`。
- **大型 DAG Spec（3+ 票或多 Wave 并行）**：采用 **按 Wave 集成支路 + Per-Wave PR 合入 `main` 模式**：
  1. 每个 Wave 从最新 `main` 拉出集成支路；跨模块共享接口/契约先合入集成支路，再派发并行 worktree；控制单次 PR Diff 规模适中（超出时拆分为独立可审子切片）；
  2. 协调者按 Frontier 派发并行 Implementer（每票独占一个 `.worktrees/issue-<N>-<slug>`），验完合入集成支路后立即清理对应 worktree；
  3. 本 Wave 全票合入集成支路后，进入阶段 5–6 开 Per-Wave PR；合入 `main` 后自动关闭本 Wave 工单并解锁下一 Wave。

### 4.2 Worktree 隔离与执行纪律（强约束）
1. **认领占位**：先 `gh issue edit <N> --add-assignee @me` 并留启动 comment（记录 worktree 路径、分支名与切片计划）。
2. **创建独立 Worktree**（仓库根 `.worktrees/` 加入 `.gitignore`）：
   ```bash
   git worktree add .worktrees/issue-<N>-<slug> -b feat/issue-<N>-<slug> <base-branch>
   ```
   - **Write Allowlist 约束**：每名 Implementer 只修改 Detailed Design 分配给该票的路径；若必须跨边界改动，先停手回到规划层协调。
3. **TDD 切片闭环**：在 worktree 内遵循 `/tdd` 垂直切片循环（确认测试切缝 → 先写失败测试 → 最小实现转绿）；上下文过长先 `/handoff`。
4. **合入与清理**：分支合入目标支路后立即清理：
   ```bash
   git worktree remove .worktrees/issue-<N>-<slug>
   git branch -d feat/issue-<N>-<slug>
   ```

结束时在 Issue 发布 `[feature-dev stage 4 done] <分支/PR 与切片交付摘要>`。

---

## 阶段 5：分层门禁验证

按成本与覆盖范围逐级推进，任一级失败不得进入下一级：

1. **本地静态与测试基线**：
   ```bash
   {{VERIFY_CMD}}
   # 或分步执行：
   {{BUILD_CMD}}
   {{TEST_CMD}}
   {{DOCS_GATE}}
   ```
2. **风险分层端到端门禁**：
   - 触碰 `{{RISKY_PATHS}}` 的改动 → 在隔离容器或测试环境执行 `{{E2E_GATE}}`（先窄后宽、统计摘要记入 Issue）。
   - 纯文档 / CI 改动 → 本地构建、测试与 `{{DOCS_GATE}}` 即可。
3. **共享环境红线**：若门禁触发 `{{SHARED_ENV_WARNING}}` 风险，立即停跑、保留现场取证、在 Issue 内声明影响面并等待维护者决策。

结束时在 Issue 发布 `[feature-dev stage 5 done] <门禁命令、通过/失败计数与日志摘要>`。

---

## 阶段 6：PR、漂移审计、契约固化与外部评审（实现后闭环）

本批全部工单合入工作分支后，按顺序执行五步闭环：

1. **本地基线复验**：运行 `{{VERIFY_CMD}}` 确认全绿，无未剥离调试日志或临时文件。
2. **使用 `/pr` skill 创建 `--draft` PR（并行触发 CI）**：
   - 正文必须含 `/pr` 规范三段：`## Summary`（变更结构图 + `Part of #<SPEC>; Closes #<tickets>`）、`## Evidence`（执行级前后实证）、`## Merge Danger`（双向门与爆炸半径）；
   - 推送分支并建 `--draft` PR 指向 `main`，第一时间拉起 CI。
3. **漂移审计（设计-代码对齐核查）**：
   - 运行 `/wave-closeout`（包装技能：读取已安装的 user-invoked `egm-drift-report` / `egm-bootstrap` 的 `SKILL.md` 并按原步骤执行第 3、4 步，原技能文件保持不动）；
   - 将本次 PR 改动的代码逐项核对对应设计文档 / SPEC Issue，漂移报告写入仓库之外的 `$TMPDIR`；
   - 重点排查四类漂移：文档有但代码缺失的特性、结构/Schema/API/ABI 字段缺失、将动态逻辑写死为硬编码捷径、实现偏离约定架构模式。发现实质漂移立即修复并复跑 `{{VERIFY_CMD}}`。
   - 完成判据：每条漂移要么已修复且验证通过，要么有操作者的明确接受。
4. **`README.md` 契约固化并推送 PR（`/wave-closeout` 第二步）**：
   - 在新落地或显著演进的模块目录生成或更新 EGM 规范的 Peanuts & Hay `README.md`；
   - 确保只记录从真实源码提取的公开接口（`[file:symbol]`）、不变量、副作用与可复现验证命令，一并推送至 PR 分支。
   - 完成判据：本次 PR 新增的每个公开接口点（导出函数/类型、公开头/端点、CLI/配置项）在所属模块 `README.md` 中均有 `[file:symbol]` 引用。
   - 记录：`/wave-closeout` 以一条首行为 `[wave-closeout done]` 的 `gh pr comment` 将漂移结论、改动的 `README.md` 或操作者豁免回填 PR（本流程预先授权）。
5. **通过机械闸门后标记 Ready 并触发评审**：
   - 评审交给独立第三方/跨模型 Review Agent；无外部评审时回退到内部 `/code-review` 的 Standards / Spec 双轴子代理。两种情况下 diff 通读都发生在评审者独立上下文中，主会话只做决定。评审者与回填者均遵循下文《评审标准》。
   - 完成判据：第 3、4 步已完成，且 `{{PR_READY_CMD}}` 通过（机械核对 CI 无 failing/pending、正文含 `/pr` 三段、每个 `Closes` 关联的 Issue 无未勾选项、带 Required/Critical 标记的评论已有 addressed 回复、与 base 无冲突）。通过后再执行 `gh pr ready`。

---

## 评审标准（判断类规则，Stage 6–7 共用）

机械规则由项目 lint 与 `{{PR_READY_CMD}}` 把关；以下是只能由评审者判断的五条：

1. **Spec 轴 = 关联 Issue 的 DoD**：逐条引用并标注状态。全部勾选才写 `Closes #N`；有未完成项时写 `Refs #N`，并为未完成的门禁开后续 Issue——Agent 自己跑不了的门禁（基准压测、集群联调等）同样如此。
2. **loopback 是网络边界，不是多用户主机上的鉴权边界**：在只读监听口上新增可写路由或控制面属于安全面变更，要求默认关闭的启动期开关，并在部署模板与端口注释中写明。
3. **spec 点名的交付物与代码同等对待**：spec 要求而实现里缺失的非代码/可观测性交付物（如监控指标、链路埋点、基准数据、部署模板）单列为 Required；代码质量不抵消它。
4. **评审结论以 PR 评论为准**：评审结束当轮就以 `gh pr comment` 回填（本流程预先授权）；回填之前，会话里的结论不算评审。
5. **先读已有评审再动手**：评审或标记 Ready 之前，先读 PR 上已有的评论与评审（`gh pr view --comments`）；已有评审时只补它的缺口。

---

## 阶段 7：Review Comments 闭环、合入与 SPEC 收口

1. **逐条解决 PR Comments**：按评审意见修复问题并回复；所有 `Critical` / `Required` 类缺陷修复必须同步沉淀永久回归测试；若修改了公开接口或核心不变量，同步更新对应模块 `README.md` 并复跑 `{{VERIFY_CMD}}`。
2. **合入 `main` 与清理**：
   - **Squash 与堆叠 PR 卫生**：采用 squash 合并时，PR 标题须符合 conventional 格式，多工单 PR 的 `Closes #N` 汇总在合入 `main` 的父 PR 正文（合入集成支路不触发自动关票）；当本地仍有 worktree 检出该分支时，`gh pr merge --squash` 勿附 `--delete-branch`，先 `git worktree remove` 再删分支。
   - 合入后核查关联 Issue 状态，解锁下一批 `blocked_by` Frontier。
3. **最终 SPEC 收口（全票完成后）**：在父 SPEC Issue 发布最终验收报告（逐条对照 User Stories 与验收标准、偏差归因、遗留缺陷链接与验证基线），获维护者 sign-off 后关闭 SPEC；提案、design、`concepts_brief.md`、ADR 原地保留以维持溯源链。

---

## 快速命令参考

```bash
# 1. 判定当前阶段与下一步
{{DEV_STATUS_CMD}}

# 2. 绑定 GitHub 原生阻塞依赖（<blocker-db-id> 是数据库 id，不是 #号）
gh api repos/<owner>/<repo>/issues/<blocker-num> --jq .id
gh api --method POST repos/<owner>/<repo>/issues/<child-num>/dependencies/blocked_by -F issue_id=<blocker-db-id>

# 3. 认领 Frontier 并创建隔离 worktree
gh issue edit <N> --add-assignee @me
git worktree add .worktrees/issue-<N>-<slug> -b feat/issue-<N>-<slug> main

# 4. 本地与端到端门禁见占位符表（{{VERIFY_CMD}} / {{BUILD_CMD}} / {{TEST_CMD}} / {{DOCS_GATE}} / {{E2E_GATE}}）

# 5. gh pr ready 前的机械闸门
{{PR_READY_CMD}}

# 6. 合并后清理 worktree 与临时分支
git worktree remove .worktrees/issue-<N>-<slug>
git branch -d feat/issue-<N>-<slug>
```
