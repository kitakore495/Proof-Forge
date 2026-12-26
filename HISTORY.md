# Proof Forge 历史版本说明（v1.0 至 v3.9）

## v3.9 · 公开整数不变量基准

从仓库根目录离线运行，无需密钥。第一条输出主结果，第二条列出证明候选和每项检查，第三条输出补充诊断。

```powershell
.\.venv\Scripts\python.exe -m experiments.public_inv --replay experiments/inv_samples.jsonl
.\.venv\Scripts\python.exe -m experiments.public_inv --replay experiments/inv_samples.jsonl --details
.\.venv\Scripts\python.exe -m experiments.inv_audit experiments/inv_samples.jsonl
```

[基准来源、许可与筛选说明](experiments/sygus2016/README.md) · [全部 67 条清单](experiments/sygus2016/manifest.json)

范围限定在 LoopInvGen 收录的 2016 SyGuS LIA 不变量目录。67 个关系系统全部解析且初始条件非空。按名字排除 41 个变体，再排除与开发案例结构相近的 inc、dec 和 w1，保留 23 个。只按参数位置重命名后，没有发现三个关系均等价的同维题对。以上无法排除其他相似题或模型预训练接触。

**SAFE 只表示归纳安全性。** 直接使用原始整数关系 P、T、Q。对每份候选 I，检查 P 非空，并证明 P ⇒ I、I(s) ∧ T(s,s′) ⇒ I(s′)、I ⇒ Q。允许非确定转移，不给未约束变量添加原值假设。此入口不翻译 Python，不判定终止，不报告官方竞赛成绩。UNKNOWN 表示当前候选未证。

| 方法 | SAFE | UNKNOWN | 格式不支持 |
|---|---:|---:|---:|
| 符号模板筛选 | 18 | 5 | 0 |
| 一次模型提议 | 10 | 9 | 4 |
| 联合筛选 | 19 | 4 | 0 |

符号组把目标、初始合取项以及整数界和差分模板放入候选池，用初始化和保持反模型删除不成立的子句。模型组直接检查单次输出。联合组将同一输出的顶层合取项加入符号池，解析失败则复用符号组。筛选预算 5 秒，最终每项独立求解上限 5 秒。一次 DeepSeek Flash 采集共 23 次请求、8273 token，温度 0.6。重新采集需 DEEPSEEK_API_KEY，显式执行 python -m experiments.public_inv --capture ../new-inv.jsonl 会发起付费请求。

模型额外解出 ex23，联合组恰好覆盖前两组的并集。9 题的目标本身就是归纳不变量。仅修正四条回答中的单等号后，模型也未多通过题目。这两项为事后诊断，保留原始评分。模型可能见过公开数据，结论限于此次样本和预算。

## v3.8 · 只差退出条件时，怎样补全证明？

离线演示。第一条命令展示退出反模型，第二条尝试从常量步长推导额外约束，第三条独立复核。输出文件必须尚不存在。

```powershell
.\.venv\Scripts\python.exe -m proof_forge.strengthen examples/clock.py examples/clock_weak.toml
.\.venv\Scripts\python.exe -m proof_forge.stride examples/clock.py examples/clock_weak.toml --save clock_checked.toml
.\.venv\Scripts\python.exe -m proof_forge verify examples/clock.py --spec clock_checked.toml --proof-only
.\.venv\Scripts\python.exe -m experiments.exit_report experiments/exit_samples.jsonl
```

strengthen 也可用 --add "(t - old_t) % 24 == 0" 手工补强，配合 --save 只导出已证结果。仅接受非空输入域、退出检查为 sat 且另外四项均为 unsat 的初始证明。保留原规约、不变量和度量，增加一个合取项后重新检查所有义务。失败的退出状态可能不可达。

**预先设定的实验**。12 个新构造程序，DeepSeek Flash 温度 0.6，每题先请求一次。4 题直接证明，3 题只有退出义务失败，5 题还有其他失败。对符合条件的每题执行四次独立请求，随机顺序，每种策略一次。原题重试和等价改写生成完整线索，另外两组保留原线索，分别在有无退出反模型时请求一条补充约束。全部按原始规约判分。四组各修复 0/3，传统单子句模板修复 1/3。共 24 次请求、4706 token。仅三题进入对照，不足以判断反模型反馈普遍无效。

**看过结果后的探索**。stride 仅在符号化单步差值化简为整数常量、初值为常数或原始参数时推断关系。步长为零就猜变量保持初值，绝对步长大于一就猜变化量可被步长整除。过滤无法排除已知反模型的候选，再全量复核。对上述三题修复 3/3，不能计入预设对照或视为盲测成绩。

experiments.exit_study --replay experiments/exit_samples.jsonl 可逐题检查原实验，回放时验证留存的退出赋值确实违反原义务。重新采集用 python -m experiments.exit_study --capture ../new-exit.jsonl，需 DEEPSEEK_API_KEY，最多 60 次付费调用，不会覆盖已有文件。

## v3.7 · 等价改写能超过重复采样吗？

```powershell
.\.venv\Scripts\python.exe -m experiments.budget_report experiments/budget_samples.jsonl
.\.venv\Scripts\python.exe -m experiments.budget --replay experiments/budget_samples.jsonl
```

第一条输出汇总，第二条逐题复核。只读仓库内的 48 条响应，不用密钥。测试用 python -m unittest discover -s tests。单独采集可用 python -m experiments.budget --capture ../new-run.jsonl，需要 DEEPSEEK_API_KEY，会发起最多 48 次付费请求。

固定 8 个新构造程序，按线性、整除、边界、周期四类各取两题。每题的两种人工规约先经 Z3 等价检查。AA 和 BB 各重复一种写法，AB 各问一次。各组独立请求，不共享样本，随机顺序种子 3701，deepseek-flash 温度 0.6，每次最多 1024 输出 token。每组每题两次，任一候选对两份要求都能证明功能正确性及终止性就记一分。失败和无效回答均占用名额。完整数据才汇总。

| 策略 | 通过题数 | 总 token |
|---|---:|---:|
| AA | 5/8 | 3136 |
| BB | 4/8 | 3231 |
| AB | 4/8 | 3203 |

预设主指标为 AB 通过率减去 AA 和 BB 通过率的均值，本次为 −6.25 个百分点。AB 相对 BB 多解 spend、少解 week，相对 AA 少解 relay。48 条中 20 条通过，26 条未证，2 条语法不支持。26 条未证中 21 条在退出义务上失败，其他义务也可能同时失败。完整报告列出每组失败类型与程序族。调用次数相同，token 数不同。

本轮没有观察到改写带来的总体提升。只测了一个模型，每个程序每组一次试验，程序与开发题存在相似结构，不能把这一结果外推到其他任务。v3.6 的温度和指标不同，不能直接纵向比较。

## v3.6 · 真实模型单次提议与跨规约迁移

在仓库根目录执行以下命令即可离线复核。pilot.jsonl 保存本轮 12 条模型响应与用量，不需要联网。--save 可选，要求目录尚不存在。

```powershell
.\.venv\Scripts\python.exe -m experiments.transport experiments/pilot.jsonl --save pilot-transfers
.\.venv\Scripts\python.exe -m experiments.holdout --replay experiments/pilot.jsonl
```

6 个新构造程序，每题两份经 Z3 确认等价的规约。沿用 v3.5 提示词和求解预算，DeepSeek Flash 每侧独立请求一次，未重试。共 2051 输入、362 输出 token。符号组包含 base、lift、recover、balance。各自生成的 A、B 两组线索分别在 A、B 上复核。每题只计一次。

| 程序 | 模型可跨列通过的线索来源 | 符号组中两侧都通过的方法 |
|---|---|---|
| toggle 奇偶翻转 | A | 无 |
| distance 走到原点 | 度量语法不支持 | 无 |
| drain 倒数 | A、B | 全部 |
| bundle 满七装箱 | B | recover、balance |
| split 交替分配 | 无 | 无 |
| catchup 追及 | 无 | 无 |

**预设主指标**要求同一种方法两侧均能生成可迁移线索。模型 1/6，四个符号方法取并集 2/6。双方均通过 1 题，仅符号通过 1 题，均未达标 3 题，1 题因无效候选单列。distance 的条件表达式和 abs 调用超出当前语言。INVALID_PROPOSAL 不能解释为程序错误。

**事后分析**允许任一侧成功。模型 3/6，符号组 2/6。两个 HINT_GAP 的方向相反。transport 只导出单侧成功且在另一份原始规约上重新通过的结果。CSV 中 primary 保留预设分组，model_origins 和 symbolic_any 报告探索性结果。这组样本小，包含与开发题相近的算法，也没有同一提示重复采样对照。无法据此推断改写有因果收益或模型普遍优于符号搜索。

重新采集需设置 DEEPSEEK_API_KEY 并显式运行 python -m experiments.holdout --capture ../fresh.jsonl，最多 12 次付费请求。新采样可能变化。仅重放公开记录可复核本轮结论。

## v3.5 · 先测更强的符号基线，再测模型

在项目根目录运行。首次安装见下方。默认完全离线。

```powershell
.\.venv\Scripts\python.exe -m proof_forge compare examples/transfer.py examples/transfer.toml examples/transfer_balance.toml --mode balance
.\.venv\Scripts\python.exe -m experiments.paired
```

balance 也可通过 verify --auto --balance 使用。从循环入口的常量或原参数快照构造变化量，猜测 Δx ± k·Δy = 0。系数取 1 和源码中最多三个大于 1 的整数。最多 32 条新模板，共用 64 条上限，可能挤掉旧模板。按初始化和保持性反模型删减，再独立验证五项义务。不能覆盖一般线性关系。

4 个自建案例 × 两种等价写法，每种方法每题输出一张交叉矩阵。两行均跨列通过的题数为 base 0/4、recover 0/4、balance 1/4。control 4/4 是看到结果后设计的正对照，同一条参考线索给两行。没有外部模型实测，没有独立盲测。JSONL 中 generation_ms 为生成用时，elapsed_ms 为单格复核时间，超时沿用 v3.4 口径。

可选的付费实验要求在本机环境中配置 DEEPSEEK_API_KEY。仅 capture 会向 DeepSeek 官方接口发送内置程序、单份规约和固定提示词，共 8 次，每次最多 1024 个输出 token。输出文件须不存在。请把响应保存在仓库外。

```powershell
.\.venv\Scripts\python.exe -m experiments.paired --capture ../responses.jsonl
.\.venv\Scripts\python.exe -m experiments.paired --replay ../responses.jsonl
```

每侧限一个候选。记录模型名、服务返回的 token 用量、延时及提示词摘要。重放拒绝重复记录。缺失、请求失败、提示词变动或格式错误会单列，不应从总题数剔除。摘要用于匹配输入，不能认证模型来源。离线和模型仅共享最终复核规则，生成成本不同。程序不会执行模型代码。

## v3.4 · 同一程序的两份规约，交叉复核证明线索

在项目根目录运行。首次使用按下文安装依赖。下面以 A 表示公式规约，B 表示业务不等式。

```powershell
.\.venv\Scripts\python.exe -m proof_forge compare examples/batches.py examples/batches.toml examples/batches_bounds.toml --mode lift --json matrix.json --save-b checked.toml
.\.venv\Scripts\python.exe -m proof_forge verify examples/batches.py --spec checked.toml --proof-only
.\.venv\Scripts\python.exe -m experiments.cross_contracts
```

compare 要求单循环。它先检查输入域等价且非空，再对任意合法输入和任意整数 result 检查两个目标的异或是否无解。若发现差异，会给出区分两个契约的赋值。这不代表程序实际会返回该值。

两行分别使用 A、B 提供或生成的线索，每行固定不变量与度量，在两列分别从头验证。base、lift、recover 沿用三种离线搜索并忽略文件中的 proof。supplied 使用文件中已有的 proof，可用于复核外部生成的线索。--timeout-ms 默认 5000，按原有每次求解和筛选规则计时，不是整个实验的总时限。

- BOTH_TRANSFER 表示两行都跨列通过。HINT_GAP 表示只有一行跨列通过。NEITHER_PROVES 表示两行都未能完成证明。三种情况比较均成功，退出码为 0，不能仅凭退出码推断程序正确。
- 输入域或目标不同、空前提、同一行出现 sat/unsat 冲突、文件错误会返回 2。等价检查或复核有超时或未知时返回 1。搜索预算耗尽另见 JSON 中 hints 的 log。不能从单次运行推断确定性性能差异。
- --json 输出逐格义务、线索、求解状态与单次耗时。--save-b 只在 A 的线索能通过 B 时，将其配上 B 的原始要求，独立复核后另存。若要反向迁移，交换两个参数。输出均拒绝覆盖。此命令不调用模型，不运行原始函数。
- 对照脚本输出 JSON Lines。5 个开发案例 × 4 种线索来源 × 4 个格子。每个格子检查整套证明义务，格子之间不是独立题目。对照变更前请保留未调试过的题目用于后续测试。

## v3.3 · 终止性证明失败时，修订度量还是补充不变量？

在项目根目录执行，首次使用请先按下文安装依赖。

```powershell
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament.py --spec examples/flat.toml --repair guided
.\.venv\Scripts\python.exe -m proof_forge verify examples/guarded.py --repair guided
.\.venv\Scripts\python.exe -m experiments.repair_routes
```

- 需要含 proof 的原始规约。仅对部分正确性已证、度量检查存在反模型的单循环启动修订。无需 API 或模型。可加 --feedback 写入新 JSON、--save-proof 保存已证线索。
- guided 从入口展开至多 --bound 步（默认 8，上限 64）。若有真实可达的度量失败转移，经 IR 重放核对后优先换度量。未找到则优先补充不变量，第二轮可联合修订。RANK_WITNESS 只推翻度量，不代表程序错误。未找到转移不代表不可达。修订后的证明均在原规约上重新检查。
- --repair rank、strengthen、both 各尝试一个动作。fixed 依次尝试换度量、补条件、同时修改。rank-first 和 facts-first 第二轮都允许同时修改。--rounds 设 1 到 3，默认 2，超过策略动作数时提前结束。--timeout-ms 是搜索共享求解预算，初始及复核的每条义务另计。--proof-only 不重放原始 Python，仍可用 IR 核对前缀。
- 对照脚本输出每行一个 JSON，6 个构造案例 × 7 种策略 × 2 种轮数上限。search_calls 仅计搜索，elapsed_ms 包括初始验证和复核。首轮 guided 通过 4/6，both 通过 5/6；两轮上限时均通过 5/6。数据只用于检查行为和对照设计，未测模型效果或跨题泛化。

## v3.2 · 规约写法对照与结构化反馈

下面三条命令都用相同的分批函数与不等式规约。

```powershell
.\.venv\Scripts\python.exe -m proof_forge verify examples/batches.py --spec examples/batches_bounds.toml --auto
.\.venv\Scripts\python.exe -m proof_forge verify examples/batches.py --spec examples/batches_bounds.toml --auto --lift-div
.\.venv\Scripts\python.exe -m proof_forge verify examples/batches.py --spec examples/batches_bounds.toml --auto --recover-div
.\.venv\Scripts\python.exe -m experiments.contract_forms
```

- 基线沿用 v3.1。--lift-div 从目标提取只有一个原始输入的整除子式 f，枚举“已完成量 + f(剩余量) = f(原始输入)”。没有整除子式时不会生成这类猜想。
- --recover-div 从程序里至多 4 个大于 1 的常量和至多 4 个输入猜测向上或向下整除。仅当前置条件与新旧要求异或的合取不可满足时，才用该表达式生成提示。最终验证及导出仍使用原始要求。没有找到时回退到直接提取。两种扩展互斥，扩展占用原有 64 个候选槽位中的至多 16 个。等价检查计入筛选预算。
- experiments.contract_forms 对 5 个容量、2 种经过等价检查的目标、3 种策略做 30 次验证。筛选调用数不含初始与最终独立验证。它是同一算法的参数实验，不是跨题基准。

```powershell
.\.venv\Scripts\python.exe -m proof_forge verify examples/batches.py --candidates examples/batches_retries.json --reuse-failures --feedback feedback.json
```

--feedback 只写入新文件。proof_verdict 是证明阶段的结论。diagnosis 单列后续重放证据。offline_rounds 记录通过语法检查的候选及局部失败，before 和 after 指验证条件中的状态，可能不可达。--reuse-failures 仅在同一次离线复核中使用，旧赋值必须满足新义务的完整否定才能跳过求解。任何成功证明仍要逐项通过 Z3。offline_vc_queries 和 offline_vc_hits 只统计候选的证明义务，不含前置条件检查和反例搜索。示例候选为人工构造。

## v3.1 · 从规约搜索循环不变量和整数度量

在仓库根目录运行。首次使用请先按下文安装依赖。无需联网或 API 密钥。

```powershell
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament.py --spec examples/tournament_contract.toml --auto
.\.venv\Scripts\python.exe -m proof_forge verify examples/batches.py --auto
.\.venv\Scripts\python.exe -m proof_forge verify examples/batches.py --candidates examples/batches_candidates.json
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament_bug.py --spec examples/tournament_contract.toml --auto
```

1. --auto 只使用人工确认的 [contract]。即使规约文件附有完整 [proof]，搜索也会丢弃其中的答案。无循环程序直接用 verify。
2. 给循环头变量枚举至多 64 个下界、比较、和差关系。用反模型迭代删去初始化或保持性失败的子句。尝试至多 32 个整数度量。若五项义务成立，尝试逐条去掉冗余子句，最后从头独立复核。超时或未知时复核手头的候选。--timeout-ms 是模板筛选的共享预算，域检查、最终验证和反例搜索另计。
3. --candidates 接收 1 至 32 项的 JSON 数组。每项只含 invariant、rank 两个字符串，按顺序独立检查。全失败时优先展示部分正确性已证、其次终止性已证的一组。每条证明义务独立计时，不能跨候选拼接结论。示例为人工编制，不是在线模型结果。
4. 两种模式互斥。可加 --save-proof 文件名.toml 另存已证的规约和线索，拒绝覆盖。用普通 verify 加 --spec 读取该文件重新验证。导出物需要验证器复查，不是独立证明证书。--proof-only 关闭原程序重放。
5. 预期四个结果为 PROVED、UNKNOWN、PROVED、DISPROVED。分批任务需要涉及整除的守恒关系，当前模板未包含它。小规模样例用于功能回归，不能据此估计 AI 收益。

## v3.0 · 从验证失败到可重放的反例

在项目根目录用同一份淘汰赛规约比较正确和错误实现。首次使用先按下文安装依赖。

```powershell
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament.py
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament.py --spec examples/tournament_weak.toml
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament_bug.py --spec examples/tournament.toml
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament_bug.py --spec examples/tournament.toml --replay 6
```

| 场景 | 结果 | 退出码 |
|---|---|---|
| 证明全部通过 | PROVED | 0 |
| 证明未完成，未确认真实错误 | UNKNOWN | 1 |
| 空前提、输入非法、检查异常或模型冲突 | INVALID_SPEC 或错误诊断 | 2 |
| 合法输入重放，确认返回值违反规约 | DISPROVED | 3 |

- verify 在部分正确性未证且输入域非空时自动搜索。只缺终止性证明时不搜索返回值错误。--proof-only 保留 v2.0 的纯符号模式，不执行原函数。
- --bound 8 表示逐一检查恰好执行 0 到 8 轮后退出的路径。默认 8，可设 0 到 1000。最先找到的深度不保证输入数值最小。搜索不使用候选不变量或度量。--timeout-ms 对每条证明义务分别计时，额外为整次反例搜索设置共享求解预算，默认 5000 毫秒。
- NO_WITNESS 表示该范围已检查完。SEARCH_TIMEOUT 和 SEARCH_UNKNOWN 表示未完成。任何一种均不能升级成证明。--replay 按形参顺序指定整数，替代自动搜索。MATCH 只表示该输入通过。REPLAY_LIMIT 与 REPLAY_TIMEOUT 不能证明死循环。
- 对满足前提的候选，先按 IR 运行并记录轨迹，再用独立 CPython 进程重放经过前端检查的同一份源码。两者返回值一致且具体后置条件为假才确认违反规约。轨迹来自 IR。简单的 result == 表达式会显示期望值，其他规约直接展示条件。
- 仅用于受信任、满足受限语法的本地小程序。子进程采用 -I -S、限制内置名称及 2 秒超时，不提供完整沙箱或内存隔离。规约是否符合人意仍由人确认。未接入 AI。

## v2.0 · 从 Python 源码生成验证条件

从项目根目录执行以下命令。首次使用先按下文安装依赖，建议 Python 3.13。

```powershell
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament.py --verbose
.\.venv\Scripts\python.exe -m proof_forge verify examples/batches.py
.\.venv\Scripts\python.exe -m proof_forge verify examples/round_up.py
.\.venv\Scripts\python.exe -m proof_forge verify examples/tournament.py --spec examples/tournament_weak.toml
```

前三项预期为 PROVED。最后一项删去了守恒关系，退出义务会有局部反模型，终止性仍已证，整体 UNKNOWN。加 --proof-only 可禁用 v3.0 的重放。每次求解的预算可通过 --timeout-ms 设置，默认 5000 毫秒。退出码依次为成功 0、未知 1、输入错误或空前提 2。

### 如何验证自己的函数

使用下文 v1.1 的语法子集，在函数文件旁放同名 TOML。也可用 --spec 指定另一份。例如 matches(n) 对应以下内容。

```toml
[contract]
requires = "old_n >= 1"
ensures = "result == old_n - 1"

[proof]
invariant = "n >= 1 and total + n == old_n"
rank = "n - 1"
```

- contract 是人工确认的目标。requires 仅引用 old_ 加原形参名，ensures 另可引用 result。无条件限制可写 0 == 0。只有非空输入域才能证明。请检查后置条件是否完整表达了需求。
- 有循环必须给出 proof，无循环应省略。invariant 和 rank 可以引用原始输入和循环头已定义变量，不允许当前变量与输入快照同名。整数度量要求进入循环时非负且每次迭代严格下降。
- 表达式与源码用相同的整数、比较与逻辑子集。规约仅按表达式解析，不支持函数调用。TOML 字段必须精确匹配。循环内首次赋值的临时变量不属于循环头状态。
- symbolic.py 依次符号执行循环前缀、单次循环体和退出后的语句，分支用 Z3 If 合并。core.py 分别检查五个循环义务。无循环时只检查前提能否推出返回目标，终止性来自受限语法。--verbose 可查看代入结果和每项命题。
- 验证基于数学整数、总定义运算和受信任的翻译，忽略实际资源耗尽。手写与自动模型等价测试只覆盖淘汰赛一例。v3.0 增加了重放，尚无 AI 推断。

## 旧版入口与语法范围

**v1.1** 增加 Python 子集前端。读取文件后展示带行号的结构化中间表示（IR），可选用具体输入执行。下面的命令在项目根目录运行，首次安装见后文。

```powershell
.\.venv\Scripts\python.exe -m proof_forge inspect examples/tournament.py --run 7
.\.venv\Scripts\python.exe -m proof_forge inspect examples/round_up.py --run -5 1
.\.venv\Scripts\python.exe -m proof_forge inspect examples/tournament.py --run 7 --max-iterations 2
```

依次得到 6、−1 和 UNKNOWN。不带 --run 时只显示 IR。循环上限默认 10000 轮，达到上限时若仍需继续则退出码为 1。输入错误为 2，正常查看或执行为 0。单次返回值不能证明所有输入正确。

### 支持范围

- UTF-8 文件，仅一个普通函数。参数为整数，可写 int 注解。函数最后一条语句返回整数。
- 单变量赋值和增强赋值，整数加减、常量乘法、正整数常量整除和取模。条件为单次整数比较及 and/or/not 组合。
- if/elif/else，至多一个函数顶层 while。分支合并时只保留两侧都已定义的变量。循环体可能一次都不执行。
- 暂不接收类、调用、导入、容器、布尔值作为整数、链式比较、提前返回、嵌套循环与 while-else。先把力扣包装拆成独立函数。
- frontend.py 检查 AST 并转换，ir.py 定义结构，interpreter.py 按顺序执行，inspect_cli.py 展示结果。inspect 命令不会导入或执行源文件，仅在测试中调用仓库自带的可信参考函数。循环轮数限制不能替代内存、时间等资源隔离。
- tests/test_frontend.py 覆盖 897 组 Python 与 IR 返回值对照。有限样本不能证明转换始终可靠。

### 手写模型验证（保留 v1.0 功能）


用 Z3 检查手写整数循环模型。演示题为力扣 1688「比赛中的配对次数」。验证核心不依赖题号，测试中另有固定容量分批计数模型。此验证入口不读取 Python 源码，不调用 AI，也不判定真实程序错误。

## 本机运行（PowerShell，Python 3.12 / 3.13）

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m proof_forge --verbose
.\.venv\Scripts\python.exe -m proof_forge --case weak
.\.venv\Scripts\python.exe -m proof_forge --case flat
.\.venv\Scripts\python.exe -m proof_forge --case empty
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

已有环境可跳过前两行。安装后可以离线运行。每次求解默认上限 5000 毫秒，可用 `--timeout-ms` 调整。

| 场景 | 改了什么 | 部分正确性 | 终止性 | 结论及退出码 |
|---|---|---|---|---|
| correct | 完整不变量和度量 | 已证 | 已证 | PROVED 0 |
| weak | 删除守恒关系 | 未证 | 已证 | UNKNOWN 1 |
| flat | 度量恒为 0 | 已证 | 未证 | UNKNOWN 1 |
| empty | 前置条件矛盾 | 跳过 | 跳过 | INVALID_SPEC 2 |

## 如何读证明

原始队伍数 N ≥ 1，循环头有 n 支队伍、已打 t 场。每场恰淘汰一队，故目标为 t = N − 1。初始 (n,t) = (N,0)。当 n > 1 时，新状态为 (⌊(n+1)/2⌋, t+⌊n/2⌋)，两式都读取旧 n。

不变量 I 为 n ≥ 1 且 n + t = N。度量 V 为 n − 1。先要求输入域可满足，再在此前提下检查下列命题。

1. 初始状态满足 I。
2. 若 I 且仍要循环，则下一状态满足 I。
3. 若 I 且退出，则满足目标。
4. 若 I 且仍要循环，则 V 非负。
5. 若 I 且仍要循环，则下一状态的 V 严格更小。

前三项证明若返回则结果正确。第 1、2、4、5 项证明终止。对每条命题的否定求解，unsat 表示没有违反命题的状态。sat 仅说明这条命题有反模型，尚未证明状态从入口可达。超时和其他 unknown 保留求解原因。

## 阅读路径与信任边界

- `proof_forge/tournament.py` 提供模型和证明线索。
- `proof_forge/core.py` 中 Loop.obligations 进行同时代换，verify 检查输入域及否定命题，Report 汇总结论。
- `proof_forge/__main__.py` 负责终端演示，`tests/test_core.py` 给出其他模型和回归用例。

仅使用受信任的手写 Z3 表达式。假定初始化、循环体及条件均为确定、处处有定义且会终止的数学运算，输入保持不变，状态为无界整数。模型校验检查变量、类型和元数，不检查全部操作的 Python 语义。结论依赖手工规约、建模、验证规则和 Z3。测试用例不能证明前端或验证器本身正确。
