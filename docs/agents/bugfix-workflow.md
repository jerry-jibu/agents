# Bug 修复工作流（Bug-Fix Workflow）

> 适用范围：任意软件项目的缺陷、并发竞态、数据一致性问题、崩溃与性能回退。新特性开发走 [feature-workflow.md](feature-workflow.md)，两套流程共享 `git worktree` 隔离纪律、分层门禁与 Issue 枢纽规范。
> 技能映射（**直写技能名**；上游改名时全局替换并重跑 `hack/doctor.sh`）：
> 取证 → Issue（`/triage`）→ [`/diagnosing-bugs`](#阶段-2根因分析) → 方案决策（必要时轻量 `/egm-review-loop` 或 `/egm-brainstorm`）→ `git worktree` + [`/implement`](#阶段-4git-worktree-隔离实现implement--tdd)（内驱 [`/tdd`](#阶段-4git-worktree-隔离实现implement--tdd)）→ 分层门禁 → [`/code-review`](#阶段-4git-worktree-隔离实现implement--tdd) → 合并关闭（必要时轻量 `/egm-review` 单轮）→ 回归资产沉淀（必要时 `/egm-drift-report`）。
> Agent 入口：`/bug-fix` —— 用 `{{DEV_STATUS_CMD}}` 判定当前阶段，每次只执行一个阶段并写记录（记录格式见核心原则「有迹可循」）。
> 配套文档：[issue-tracker.md](issue-tracker.md)（`gh` 命令约定）、[triage-labels.md](triage-labels.md)（标签词汇）——**由 `/setup-matt-pocock-skills` 在目标项目初始化产生，本 repo 不 track**。

## 前置条件

> **目标项目需先执行 `/setup-matt-pocock-skills` 初始化**（产生 `issue-tracker.md`、
> `triage-labels.md` 等配套）。本模板只引用不携带。

## 项目占位符（套用时逐项替换）

| 占位符 | 含义 | 示例 |
|---|---|---|
| `{{BUILD_CMD}}` | 构建/编译命令 | `go build ./...`、`pnpm build`、`cargo build` |
| `{{TEST_CMD}}` | 全量测试命令 | `go test -race ./...`、`pnpm test`、`pytest` |
| `{{DOCS_GATE}}` | 文档门禁命令（如有） | `make docs-check` |
| `{{RISKY_PATHS}}` | 触碰即需端到端门禁的高危路径清单 | 核心服务/协议层/部署脚本/迁移路径 |
| `{{E2E_GATE}}` | 测试环境或隔离容器最小冒烟步骤 | 部署手册中的最小验证序列 |
| `{{SERVICE_LOGS}}` | 服务日志取证入口 | 系统服务日志、容器 logs、崩溃转储目录 |
| `{{TROUBLESHOOTING_MANUAL}}` | 排障手册/运维手册链接 | `docs/reference/…`、runbook |
| `{{SHARED_ENV_WARNING}}` | 共享测试环境的破坏性操作红线 | 重启/清理数据目录/重装/全量压测需维护者决策 |
| `{{DEV_STATUS_CMD}}` | 阶段定位命令 | `make dev-status ISSUE=<N> FLOW=bug` 或 `python3 ~/.agents/skills/bug-fix/scripts/dev_status.py --issue <N> --flow bug` |

---

## 核心原则：GitHub Issue 是协作的唯一枢纽

**一切关键信息必须落在 Issue 的 comment 里，且所有修复必须在隔离的 `git worktree` 中完成。** Agent 的会话上下文跨窗口即丢失；可复现的失败探针与 Issue 评论链才是人类与后续 Agent 接管的唯一依据。

| 铁律 | 内容 |
|---|---|
| **有迹可循** | 每个阶段结束，关键产出（指纹、复现命令、根因链、门禁日志摘要、回归测试名）**必须以 comment 形式记入 Issue**；仅留在终端或会话里的结论视为未发生。记录评论以 `[bug-fix stage N done]` 开头（N = 0..7）；操作者豁免某阶段时写 `[bug-fix stage N done] waived — <原因>`。`{{DEV_STATUS_CMD}}` 据此判定当前阶段并给出下一步。 |
| **证据先于修复** | 没有能让测试稳定变红的最小复现（单测/Sanitizer/反例种子/失败日志行），不开修复 PR——`/diagnosing-bugs` 纪律。 |
| **强制 `git worktree` 隔离** | **严禁**直接在主工作树中修改或与其它 Feature/Bug 会话共用目录。每次修 Bug 必须切出专属 worktree（`.worktrees/fix-issue-<N>-<slug>`，分支 `fix/issue-<N>-<slug>`），彻底杜绝多会话误提交他人文件或 `detached HEAD` 事故；合入后必须 `git worktree remove` 清理。 |
| **破坏性操作必须决策** | 共享测试环境上的重启、清空、重装或破坏性压测（`{{SHARED_ENV_WARNING}}`）：在 Issue 里声明影响面并以选项形式等维护者决策；Agent 不得自主执行。 |
| **副作用立即立票** | 修复过程中发现的每个无关新问题 → 立即单开独立 Issue 并交叉链接回原 Issue（`See #<N>`），禁止在同一 PR 中夹带越界重构。 |

**各阶段必须记入 Issue Comment 的内容**：

| 阶段 | 必须记录的内容 |
|---|---|
| 1 开 Issue | 指纹 / 错误码 / 崩溃或失败摘要 / 最小复现序列 / TDD 验收标准（Issue 正文） |
| 2 根因分析 | 完整因果链（触发输入 → 状态变化 → 错误路径）、探针输出或外部系统日志指纹 |
| 3 方案决策 | 常规修复直接说明修复边界；触及 ABI/状态机/跨模块/共享设施时列出选项 ①②③ + 影响面 + 维护者最终选择 |
| 4 实现 | worktree 路径、分支名（`fix/issue-<N>-<slug>`）、TDD 红→绿回归测试名与切片清单 |
| 5 门禁验证 | 执行命令、通过/失败计数、失败分类统计、日志摘要（不含调试打印） |
| 6 合并关闭 | Commit/PR 链接、验证证据摘要、**遗留问题清单**（每条链接新 Issue）、回归资产清单 |
| 7 回归资产沉淀 | 已固化的测试/不变量检测器/手册/配置样例路径及文档同步结论 |

---

## 总览

```text
[0 现场取证] ──→ [1 开 Issue] ──→ [2 根因分析] ──→ [3 方案决策]
  日志/栈/种子     指纹+验收       三层探针复现       常规直修；高风险/破坏性
  不盲改           入正文          结论入评论         跑轻量 /egm-review-loop 或 /egm-brainstorm
                                                              │
[7 回归资产沉淀] ←─ [6 合并关闭] ←─ [5 分层门禁验证] ←─ [4 git worktree + /tdd 实现]
  + 必要时同步        PR + 评论      本地构建/测试        .worktrees/fix-issue-<N>-<slug>
  EGM 契约            四件套         + 高危 E2E 隔离      先红后绿 + /code-review
```

---

## 阶段 0：问题发现与现场取证（只取证，不盲改）

发现问题的第一时间**只做取证，不做修复**。按问题类型采集完整现场（入口：`{{SERVICE_LOGS}}` 与 `{{TROUBLESHOOTING_MANUAL}}`）：

| 类型 | 必须采集的证据 |
|---|---|
| 服务崩溃 / panic / Core Dump | 完整调用栈 / backtrace、`{{SERVICE_LOGS}}` 时间线、触发请求/事件序列、最近重启时间点 |
| 并发 / 竞态 / 状态机错误 | 最小确定性复现种子、Sanitizer/Race 报告或形式化/模型检验反例轨迹 |
| 数据一致性 / 存储语义错误 | 权威源 vs 派生存储对比、变更前后字节级 hash、操作时间线与并发度 |
| UI / 接口回归 | 最小请求/响应、截图或控制台错误、环境与版本信息 |

**红线**：如果复现会导致共享环境崩溃、数据损坏或服务不可用（`{{SHARED_ENV_WARNING}}`），**取证后立即停跑**，把影响面写进 Issue，等维护者决策。

---

## 阶段 1：开 Issue（结构化追踪）

用 `gh issue create --body-file -`（单引号 `<<'EOF'` 防 Shell 展开），**一个 Bug 一个 Issue**。正文必须包含以下五节（`{{DEV_STATUS_CMD}}` 据此检查结构完整性）：

```markdown
## Parent
Part of #<父票或关联票>

## 现象（含指纹）
精确的错误行 / 错误码 / 崩溃或日志失败摘要。

## 复现
最小确定性复现命令序列（能在本地/隔离容器跑出的优先）。

## 根因假设（含置信度）
高/中/低分级；证据链引用（日志行号、探针输出、查询结果）。

## TDD 验收标准
- [ ] 每条可独立断言的验收项（含必须新增的回归测试名）
```

用 `/triage` 打标：`ready-for-agent`（信息完整可独立修复）或 `needs-info` / `ready-for-human`（需人类或共享基础设施配合）+ `bug`。

---

## 阶段 2：根因分析

遵循 `/diagnosing-bugs` 方法论，按成本递增的三层工具**逐层升级，每层结论以 comment 记入 Issue**：

1. **Level 1：进程内探针与无状态单测复现（首选，零风险）**——编写最小失败测试或状态不变量检测器，在本地/内存仿真或 Sanitizer/Race 下稳定变红，定位具体分支。
2. **Level 2：隔离环境局部插桩复现**——在隔离容器或本机沙箱加统一前缀临时日志（如 `[dbg]`）结合 `{{BUILD_CMD}}` 复现。**取证后、提交前必须彻底清除所有临时调试日志。**
3. **Level 3：深度现场与外部系统分析**——按 `{{TROUBLESHOOTING_MANUAL}}` 分析崩溃转储、外部依赖状态字典与 `{{SERVICE_LOGS}}`；将出错帧、触发命令与关键状态字段解读写入 Issue。

结束时发布 `[bug-fix stage 2 done] <完整因果链与探针输出>`。

---

## 阶段 3：方案决策（含轻量 EGM 设计槽位）

普通局部代码 Bug **禁止套用冗长的 `/egm-draft` 流程**，按风险二分流决策：

- **常规实现缺陷**（局部逻辑修补、空指针、错误码映射遗漏、不改变并发协议/ABI/状态机）：在 Issue 说明修复边界并记录 `[bug-fix stage 3 done]` 后直接进入阶段 4。
- **高风险架构/并发/破坏性修复**（触及跨模块 ABI、核心状态机转移、持久化/一致性协议，或涉及 `{{SHARED_ENV_WARNING}}` 共享设施）：
  1. 在 Issue 评论列出候选方案 ①②③ + 推荐项 + 各自影响面；
  2. 执行轻量 **`/egm-review-loop`**（或轻量 **`/egm-brainstorm`** 产出 mini `concepts_brief.md`）审查修复提案；若复杂度升级为完整架构变更，转入 [feature-workflow.md](feature-workflow.md)；
  3. 等待维护者确认最终选择，同步方案摘要并记录 `[bug-fix stage 3 done] <已批准方案与影响面>` 后进入阶段 4。

---

## 阶段 4：`git worktree` 隔离实现（`/implement` + `/tdd`）

1. **创建专属 Bugfix Worktree**（基线为 `main` 或当前活跃集成支路）：
   ```bash
   git worktree add .worktrees/fix-issue-<N>-<slug> -b fix/issue-<N>-<slug> <base-branch>
   ```
2. **认领与记录**：`gh issue edit <N> --add-assignee @me`，在 Issue 评论登记 worktree 路径、分支名与打算新增的红→绿回归测试。
3. **TDD 垂直切片循环**：
   - 使用 `/implement <issue 编号>`（内驱 `/tdd`）：先新增在修复前**确定失败**的回归测试，再写最小修复转绿；只修代码不加回归测试的 PR 不合；
   - 剥离所有临时调试日志与复现样本，提交前用 `git status` 核查无无关文件，并执行 `/code-review` 双轴自查 diff；
   - **上下文卫生**：单 Bug 单会话；会话过长先 `/handoff`。

结束时发布 `[bug-fix stage 4 done] <worktree/分支、commit 与红→绿测试名>`。

---

## 阶段 5：分层门禁验证

**顺序执行，控制爆炸半径**。每轮门禁结果（执行命令、通过/失败计数、失败分类与日志摘要）必须以 comment 记入 Issue：

```bash
# 1) 本地构建 + 全量测试
{{BUILD_CMD}}
{{TEST_CMD}}

# 2) 文档改动时补跑文档门禁
{{DOCS_GATE}}

# 3) 触碰高危路径（{{RISKY_PATHS}}）时，在隔离测试环境做最小冒烟：
#    {{E2E_GATE}} —— 先窄过滤确认修复，再跑对应门禁套，证据入 Issue。
```

- **红线**：若验证触发 `{{SHARED_ENV_WARNING}}` 风险，立即停跑、保留现场取证、在 Issue 声明并等维护者决策。

结束时发布 `[bug-fix stage 5 done] <门禁命令与通过计数>`。

---

## 阶段 6：合并、清理 Worktree 与关闭

- **Commit / PR 规范**：`fix(<模块>): <一句话摘要> (Fixes #<N>)`，PR 正文写清根因、修复范围与新增回归测试名；采用 squash 合并时，`Closes/Fixes #N` 写入 PR 正文。
- **轻量偏差复核**：对涉及阶段 3 方案评审的高风险修复，合并前执行 `/egm-review` 单轮核对实现与已批准方案是否一致（实现更优则回写方案、无伤大雅则记录接受、违背方案则退回阶段 3）。
- **合并前核对**：本地与高危门禁全绿；Issue 的 TDD 验收标准逐条勾选；无未剥离调试代码或无关文件。
- **关闭评论（四件套）**必须包含：
  1. 修复 Commit / PR 链接；
  2. 分层验证证据摘要（命令、测试统计、前后对比）；
  3. **遗留/派生问题清单**（每条链接到新建 Issue）；
  4. 本次沉淀的回归资产路径清单。
- **合并后清理 worktree**（若本地仍有 worktree 检出该分支，`gh pr merge --squash` 勿附 `--delete-branch`）：
  ```bash
  git worktree remove .worktrees/fix-issue-<N>-<slug>
  git branch -d fix/issue-<N>-<slug>
  ```

---

## 阶段 7：回归资产沉淀与轻量 EGM 契约同步

每个修复周期结束后，把新防线固化进仓库并记录 `[bug-fix stage 7 done] <回归资产路径与文档同步结论>`：

| 资产类型 | 位置 | 说明 |
|---|---|---|
| 永久回归测试 | 项目回归/单元/集成测试目录 | 能在修复前稳定变红的最小回归用例 |
| 不变量检测器 / 形式化检查 | 测试或形式化目录 | 断言跨模块状态或并发不变量的临时探针转正 |
| 排障 SOP 更新 | `{{TROUBLESHOOTING_MANUAL}}` | 新故障指纹与处置路径回写手册 |
| 部署/运维手册与配置样例 | 项目部署/样例目录 | 新发现的现网陷阱、安全边界或策略样例同步 |

**轻量 EGM 同步检查**：若本次修复改变了子目录的公开接口、不变量、错误映射或副作用，同步更新对应模块的 EGM `README.md` 或跑一次 `/egm-drift-report` 检查文档是否滞后。

沉淀检查（关闭评论需逐项回答）：
- [ ] 本次 bug 的复现路径是否已有永久测试守住？
- [ ] 是否有新的不变量值得固化为检测器？
- [ ] 排障手册 / 部署手册 / 配置样例是否需要更新？
- [ ] 受影响模块的契约 `README.md` 是否已同步？

---

## 快速命令参考

```bash
# 判定当前阶段与下一步
{{DEV_STATUS_CMD}}

# 阶段产出记入 Issue（跨会话追踪的核心动作）
gh issue comment <N> --body-file - <<'EOF'
[bug-fix stage <N> done] <关键证据摘要>
EOF

# 创建与清理专属 Bugfix Worktree
git worktree add .worktrees/fix-issue-<N>-<slug> -b fix/issue-<N>-<slug> main
# 合并后：
git worktree remove .worktrees/fix-issue-<N>-<slug>
git branch -d fix/issue-<N>-<slug>

# 本地与端到端门禁见占位符表（{{BUILD_CMD}} / {{TEST_CMD}} / {{DOCS_GATE}} / {{E2E_GATE}}）

# 已修 Bug 溯源索引（Issue 即唯一记录，不建 docs 镜像目录）
gh issue list --label bug --state closed --json number,title,closedAt \
  --jq 'sort_by(.closedAt) | .[] | "\(.closedAt[:10])  #\(.number)  \(.title)"'
```
