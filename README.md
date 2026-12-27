# Proof Forge · 证明工坊

把一段受限 Python 函数和人工确认的规约交给验证器。程序先从 AST 构建整数状态转移，尝试寻找循环不变量和终止度量，再由 Z3 独立检查。线索可以来自模板、离线模型回答或人工。验证失败时，系统尝试重放实际错误输入。

## v3.27 · 用反模型预筛不变量候选

[实验记录](experiments/screen_review.md)比较同一候选顺序下的直接验证与预筛。在 10 个待修程序上，预筛组将搜索阶段的完整验证从 80 次降至 11 次，找回两个旧案例。新增样本没有额外获证。另做了 241 次事后复核，时间单列。

[预筛器](proof_forge/prefilter.py)在固定程序和度量下，用已核实的失败赋值排除违反归纳条件的候选。局部状态不代表实际输入。只有完整验证可以给出证明。实验入口默认离线，普通 check 的验证策略不变。组合计数报告会解释余数和比较观察量。

```powershell
python -m experiments.screen_review | Set-Content -Encoding utf8 screen-run.jsonl
python -m experiments.screen_summary screen-run.jsonl
python -m experiments.screen_followup
python -m proof_forge check examples/product_flags.py --bound 0
```

## v3.26 · 同一规约检查不同写法

[1822 数组元素积的符号](https://leetcode.com/problems/sign-of-the-product-of-an-array/) 有两份自写解答。[第一份](examples/product_counts.py)统计零和负数的个数，[第二份](examples/product_flags.py)只记录是否有零和负数个数的奇偶性。两者共用以下规约。

```toml
[counts]
min_length = 1
when = { zeros = "value == 0", negatives = "value < 0" }
result = "0 if zeros > 0 else (1 if negatives % 2 == 0 else -1)"
```

规约作者确认乘积符号可以化为上述分类。工具检查受限整数程序是否符合分类规约。它从结果中提取单个计数与常数的比较或取余，作为额外观察量。比如负数个数可能很大，程序却只需保存它除以二的余数。候选关系和计数非负性都要通过初始化和保持检查。

支持遍历后的连续单行条件返回及最终 return，支持结果里的条件表达式。循环内提前退出和任意分支语句仍不属于此模式。观察量受原有 32 维推断上限约束。

```powershell
python -m proof_forge check examples/product_counts.py --bound 0
python -m proof_forge check examples/product_flags.py --bound 0
python -m experiments.branch_audit
python -m experiments.joint_review
```

[整数循环独立实验](experiments/joint_review.md)比较了同一程序中修改基础关系、修改模型回答及两者轮换三种方式。新组有四个程序进入局部修复，前两种策略各修复同一个程序，轮换策略在八个候选内没有修复成功。

## v3.25 · 一次遍历组合多个计数

例如 [2529 正负数最大计数](https://leetcode.com/problems/maximum-count-of-positive-integer-and-negative-integer/) 的[原程序](examples/larger_count.py)，用两个条件和一个结果表达式描述。

```toml
[counts]
when = { positive = "value > 0", negative = "value < 0" }
result = "max(positive, negative)"
```

每个判定独立计数，允许同一元素同时命中。条件可读 value、index、length、left、right、total 和额外只读整数参数。result 只读取命名计数，支持整数加减、常量乘法、正整常量整除及取余、双参数 min 和 max。可加 min_length，默认允许空表。程序采用单个 for 遍历列表或 enumerate，最终返回整数。内置函数不能被遮蔽。

[3190 最少操作](https://leetcode.com/problems/find-minimum-operations-to-make-all-elements-divisible-by-three/) 的[解答](examples/mod_costs.py)只有一个累加器。[规约](examples/mod_costs.toml)分别统计除以三余一和余二的元素。每个非零余数恰需一步的数学归约由人确认。工具证明程序返回两个计数之和，自动推断程序变量与前缀计数的线性关系。状态维数超过 32 时现有仿射推断跳过，可能返回未知。发现错误仍须原程序重放。

```powershell
python -m proof_forge check examples/larger_count.py --bound 0
python -m proof_forge check examples/mod_costs.py --bound 0
python -m experiments.vector_audit
python -m experiments.budget_review
```

[独立的整数循环实验](experiments/local_edit.md)对 6 个新循环分别尝试两种提示。保留已有关系后，获证程序从 2 个增至 3 个，46 个常数变体没有额外获证。默认离线。

## v3.24 · 按失败义务反馈

[诊断器](proof_forge/refinement.py)从求解器结果中选择一个局部反模型，复核赋值，按失败类型生成建议。实验入口默认离线，未开启自动联网重试。

```powershell
python -m experiments.adaptive_review
python -m experiments.literal_review
python -m experiments.fresh_review
```

[实验记录](experiments/adaptive_review.md)包含全部对照与局限。11 份旧失败候选中，普通重试通过 0 份，诊断反馈通过 2 份，均来自同一程序。事后调整单个常数也能修好该程序。

另测四份[自写解答](experiments/fresh_review.py)，与原 21 份分开。[1295](https://leetcode.com/problems/find-numbers-with-even-number-of-digits/description/) 在题面 1 到 100000 的范围内，偶数位对应 10 到 99、1000 到 9999 和 100000。验证器证明程序符合这组三段计数规约，位数到区间的转换由人确认。[441](https://leetcode.com/problems/arranging-coins/description/) 的三角数规约含变量乘法，解析被拒。[2529](https://leetcode.com/problems/maximum-count-of-positive-integer-and-negative-integer/description/) 需要合并两种计数，[1539](https://leetcode.com/problems/kth-missing-positive-number/description/) 需要对缺失元素的排名作规约，均保留缺口。没有把未建模的问题算成错误程序。

## v3.23 · 外部整数参数与有序区间

在项目根目录用已安装依赖的 Python 执行。三个例子从同名 TOML 读取已确认的规约。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m proof_forge check examples/binary_search.py --bound 0
& $py -m proof_forge check examples/insert_position.py --bound 0
& $py -m proof_forge check examples/met_target.py --bound 0
& $py -m experiments.interval_review
& $py -m experiments.transfer_summary
```

- [704 查找](https://leetcode.com/problems/binary-search/description/)与 [35 插入位置](https://leetcode.com/problems/search-insert-position/description/)共用[有序区间验证器](proof_forge/interval.py)。在 `[interval]` 下指定 `goal = "first_equal"`、`"lower"` 或 `"upper"`，分别求首次相等下标（缺失返回 -1）、首个 ≥ 或首个 > 的下标（缺失返回长度）。
- 前提是非降序整数列表和固定整数目标，允许重复值和空表。只支持双端点更新、元素与目标比较等受限结构。用小于目标和小于等于目标的元素数量表示两个分界，检查访问安全、区间保持、宽度下降和退出结果。没有证明对数复杂度。
- [2798 达标计数](https://leetcode.com/problems/number-of-employees-who-met-the-target/description/)使用 `[count_match]` 下的 `when = "value >= target"`。计数和首次命中允许引用只读整数参数，也可以组合下标范围与阈值。普通扫描无需有序。

固定的 21 份主解有 15 份获证。10 个额外开发对照单列。[AI 迁移实验与离线复现](experiments/transfer_review.md)使用另一组整数循环，分别统计通过的候选和程序。没有把区间验证器的进步计入模型收益。

## v3.22 · 组合列表规约与 AI 局部补充实验

给非空整数列表定义一连串统计量，最后一个位置的结果作为返回目标。例如求连续子数组和的最大绝对值。

```toml
[sequence]
compose = "high(max(suffix(value), suffix(-value)))"
```

每个位置先算内层，再更新外层。所有前缀都含当前位置。high(value) 对全负列表返回负数。要让零参与比较，显式写 max(0, high(value))。

| 运算 | 在当前位置的含义 |
|---|---|
| value | 当前元素 |
| prefix_sum(e) | 至今所有 e 的总和 |
| high(e)、low(e) | 至今 e 的最大值、最小值 |
| suffix(e) | 以当前位置结尾的最大后缀和，允许空段 |
| streak(p) | 以当前位置结尾且连续满足比较条件 p 的项数 |
| max(a,b)、min(a,b) | 当前两个值中较大、较小的那个 |
| a if p else b | 按当前比较结果选值 |

还可用整数、加减、取负和单次比较。[组合编译器](proof_forge/stream.py) 只接受白名单语法，限 12 个统计量，程序为一次只读列表遍历。复用重复子表达式，保留部分中间极值。定义关系与推断出的不变量一起检查初始、保持、出口。失败时另用切片语义、原函数和符号执行核对短反例。信任前端、统计递推定义和 Z3。规约与原题的对应仍需人核对。中文菜单和题面助手可选以下四种目标，自定义组合可写 TOML。旧 goal 与 compose 二选一。

| 原解答 | 组合规约 |
|---|---|
| [1732](examples/stream_1732.py) | high(max(0, prefix_sum(value))) |
| [485](examples/stream_485.py) | high(streak(value == 1)) |
| [2016](examples/stream_2016.py) | high(value - low(value) if value > low(value) else -1) |
| [1749](examples/stream_1749.py) | high(max(suffix(value), suffix(-value))) |

```powershell
& $py -m proof_forge check examples/stream_1749.py --bound 0
& $py -m proof_forge spec examples/stream_485.py --goal '最长连续1的长度' --example '[1,1,0,1]=2' --out ones-preview.toml
& $py -m experiments.stream_review
& $py -m experiments.patch_review --replay experiments/patch_samples.jsonl
```

以上命令离线。v3.21 的历史审计脚本保留原始缺失规约，[新版复测](experiments/stream_review.py) 只补四份规约，不改程序。[AI 对照说明](experiments/patch_review.md) 单独比较整段替换和只补缺失条件，不改变默认验证流程。

同一批 21 个主程序获证数从 10 增至 14。1 个证明未决，6 个仍有前端和规约缺口。四个新增目标都是已知开发题。1749 另用包含零的前缀和极差作规约，同一份解答与前缀极值实现均获证。这是针对同一目标的表示对照。

## v3.21 · 跨算法评估

[逐题结论、原题链接和复现方法](experiments/leetcode_review.md) 覆盖 21 个自写主程序、4 个等价写法和 6 个错误变体。冻结 v3.20 的验证器。主程序 10 个获证，1 个证明未决，4 个缺规约，6 个同时缺规约和前端支持。扩展组只有 2/13 获证。两处整数循环未决现场共四次模型请求，未直接增加证明。仓库附离线回答与事后对照。

## v3.20 · 统计满足条件的位置，追踪变量变换后的来源

[力扣 2270](https://leetcode.com/problems/number-of-ways-to-split-array/description/) 要求统计左侧和不小于右侧和、两段都非空的分割点。[解答](examples/split_count.py) 与[规约](examples/split_count.toml) 使用同一整数列表。下面使用安装步骤中的 $py，均可离线运行。

```powershell
& $py -m proof_forge check examples/split_count.py --bound 0
& $py -m experiments.count_review
& $py -m experiments.representation_review
```

在 [count_match] 中，when 按零基下标逐项求值，返回满足条件的位置总数。index、value 是当前位置和元素，left、right 都不含当前项，所以在当前位置之后分割要用 left + value。length 是列表长度。这里还要求 index + 1 < length，避免把末项算成分割点。min_length 默认为 0，本例为 2。当前证明覆盖长度至少 2 的任意有限整数列表。未检查平台包装、资源上限或复杂度。

两种下标规约共用 [扫描验证器](proof_forge/first_match.py)。允许在循环前把 sum 或 len 赋给标量。count_match 模式下枚举整个列表，不允许提前返回。每处理一个位置，参考计数 @hits 按规约增加 0 或 1。检查初始等式、逐步保持以及遍历结束时返回值等于 @hits。仿射推断可以处理补集计数。反例搜索遵守 min_length，最多搜索到长度 8，使用原函数、符号模型和切片求和核对。

[两轮统计](proof_forge/twopass.py) 若直接追踪来源失败，会尝试从首步取两个点推测辅助变量的比例和偏移。检查首项及任意一步时，同时证明去偏移后整除和还原值的来源。JSON 的 membership.views 记录提议，只有 tracked 内的项通过联合检查。探测点本身不构成证明。分段表示仍可能未决。实验使用同一算法的多种写法，不代表独立题目或模型收益。

## v3.19 · 首次命中与跨轮来源证明

[中心下标解答](examples/pivot.py) 对应[力扣 724](https://leetcode.com/problems/find-pivot-index/description/)。[规约](examples/pivot.toml) 在 [first_match] 下用 when 指定谓词。目标是最早满足条件的下标，无解返回 −1。输入域为任意有限整数列表，包含空表。安装后运行以下离线命令。

```powershell
& $py -m proof_forge check examples/pivot.py --bound 0
& $py -m experiments.refinement_review
```

- [验证器](proof_forge/first_match.py) 支持初始化时读取 sum(列表)、一次 enumerate 从零扫描、一次 if 命中返回、末尾无解返回。允许在判断前后更新标量。谓词可使用 index、value、left、right、total，其中左右和都不含当前位置。例如把规约换成 left > right 时也要换对应解答。当前入口为 check 加 TOML，不调用模型。
- 每一步用任意整数表示当前元素，自动推断程序状态与前缀和、下标、总和之间的仿射等式。检查继续执行必未命中，提前返回必命中且返回当前下标，遍历结束时返回 −1。空前缀没有命中，继续分支将已排除范围扩展一项。遍历有限列表保证终止。信任前端、sum 和 enumerate 的数学语义、上述归纳规则和 Z3。未证明时在至多 8 项内搜索并用 CPython 与切片求和规约核对。
- [两轮扫描](proof_forge/twopass.py) 对非空且零命中的出口反模型尝试补证选值来源。先查单个变量，再联合追踪至多 12 个标量。首项、更新和最终返回都要重新检查。频率目标允许候选等于约定的无解值。JSON 中 exit_model 是精化前的抽象赋值，null 表示未约束。refinements 记录尝试，membership 记录成功条件。
- 对部分频率门槛样本，在至多 4 项且不超过 --bound 的范围内寻找两份等长输入。把第一份的首轮标量交给第二份，检查得分上界仍成立且后续出错，另核对两份原程序运行。pair_search 只诊断原摘要缺什么，不参与判定。只有真实输入重放才可判 DISPROVED。没有找到配对不代表摘要充分。
- [开发对照](experiments/refinement_review.py) 包括重置、跨变量复制、编码存储、改变扫描方向上的累计方式与错误实现。改名或变体不算独立新题。旧版数字是当时记录。

## v3.18 · 两轮扫描与频率统计

[主元素](examples/majority.py) 和 [最大值出现次数](examples/peak_count.py) 都先选出一个值，再扫描同一个只读列表。检查器对两段 Python 循环分别做归纳，再验证衔接条件和最终返回。按下方安装步骤配置好 $py 后执行以下离线命令。

```powershell
& $py -m proof_forge check examples/majority.py --bound 0
& $py -m proof_forge check examples/peak_count.py
& $py -m proof_forge spec examples/majority.py --goal 主元素 --example '[1,2]=-1' --out my_vote.toml
& $py -m experiments.two_pass_review
```

- [规约](examples/majority.toml) 中的 threshold 表示返回频率严格超过 p/q 的值，不存在或空列表返回 -1。限制为 1/2 ≤ p/q < 1，整数分母不超过 10000，确保满足者至多一个。输入允许负数，若胜出者本身为 -1，返回值与不存在时相同。其他选择规则 max、min、first、last 返回相应值在非空列表中的次数。
- [第一轮](proof_forge/twopass.py) 对任意整数 v 跟踪得分 q × 已见 v 的次数 − p × 已读长度。证明正分值一定是候选。对极值或位置目标则证明首轮所选值等于目标递推。两类证明使用不同的首轮模板。工具搜索变量角色和步长，逐项检查，未按函数名或题目匹配解法。
- 第二轮把首轮选值固定为 @key。复用仿射关系推断，跟踪匹配次数 @hits 和已处理长度 @size。末轮结束才把已处理长度等同于原列表长度。程序可数匹配项，也可以用总数减去未匹配项。两轮均为有限遍历，证明不依赖反例长度上限。
- 适用范围为两个依次遍历同一列表的顶层 for 循环，整数状态、分支、标量赋值、末尾返回。非空目标初始化可读首项。两轮结束后支持 len(输入列表)。不支持在循环中提前返回、修改列表或任意下标访问。两轮证明仅在本机进行。可以让 AI 提议菜单目标，不能用 --deepseek 或 --candidates 生成两轮证明。--save-proof 保存可重新验证的目标，证明过程用 --json 查看。
- 未证时在最长 8 项内寻找反例，同一组输入跑两轮，经原 Python、符号执行和独立频数统计交叉核对。--bound 限制列表长度。记录的 depth 为两轮合计迭代次数。
- [21 个开发样本](experiments/two_pass_review.py) 中，14 个预期正确的变体有 13 个获证，1 个未知。7 个错误均重放。未知例涉及候选是否曾经出现，现有覆盖关系无法推出。样本含改名、步长及门槛变化，并非独立算法题或盲测结果。

## v3.17 · 用范围推断复测 AI 的额外收益

[范围推断](proof_forge/ranges.py) 从程序中的整数常量生成候选上下界，检查变量、变量之差和缩放后的差值。每次发现违反候选的状态，就向外放宽边界。最终的候选要经过初始化、保持性和返回值三项独立检查。反模型只用来改进候选。只有原 Python 解答重放确认的错误才会报告为 DISPROVED。

[14 个自建程序变体](experiments/range_cases.py) 在实现前固定，包含 9 个正确程序和 5 个错误程序。旧路径和新路径共享同一批模型建议。只有旧路径未决的 7 个程序各向 deepseek-flash 请求一次，返回用量合计 1557 tokens，其中 1 次格式不支持。新路径只在自身仍未知时才用对应建议。

| 路径 | 正确程序获证 | 新增证明 | 错误重放 |
|---|---:|---:|---:|
| v3.16 离线 | 2/9 | — | 5/5 |
| v3.16 加模型 | 5/9 | 3 | 5/5 |
| v3.17 默认离线 | 8/9 | — | 5/5 |
| v3.17 加模型 | 9/9 | 1 | 5/5 |

[离散值案例](examples/discrete_sum.py) 中，范围分析知道 t 在 0 与 10 之间。[模型建议](examples/discrete_sum_ai.json) 指出 t 只能取 0 或 10，足以证明其除以 10 的余数为零。看到结果后增加的有限集合实验也达到 9/9，尚未在新数据上检验，不计入默认路径。这些变体集中考查状态表示，不能代表任意算法的成功率。

安装步骤见下方。离线复核命令如下。--replay 使用已保存的可解析候选，格式错误的一项保留为无可用候选。若改用 --live，会发送合成程序和目标，可能计费且输出可能变化。

```powershell
& $py -m experiments.range_review --replay experiments/range_responses.jsonl --finite
& $py -m proof_forge check examples/discrete_sum.py
& $py -m proof_forge check examples/discrete_sum.py --candidates examples/discrete_sum_ai.json
```

## v3.16 · 复核 AI 线索和不同的状态表示

v3.17 已将下述示例更新为离散值案例。安装后双击 ProofForge.cmd，选择右上角“求和 · 离线 AI 复核”，点击“载入示例”。确认预览后，本地验证返回未知。点击“离线复核 AI 线索”，程序从文件读取已保存的建议，重新做归纳证明。四个示例均可离线演示。“证明详情”展示具体关系和参考统计量。

对其他未知解答，只有点击“尝试 AI 线索”并同意发送解答和目标后，才会向 DeepSeek 请求证明建议。这与仅发送题面的“用 AI 理解题面”分开。真实请求可能计费，先移除隐私内容。

列表模式先匹配变量，再将解答和参考递推放在同一个状态空间中，用求解器反模型排除不成立的仿射等式。也会把只读一个变量的返回表达式应用到其他变量上，尝试还原统计量。每条候选都必须通过初始化、保持、返回检查。默认找不到证明时会先搜索可重放错误。列表模式支持 --candidates 离线关系 JSON，或显式 --deepseek 在线请求一次。保存的 TOML 可携带关系，再次检查时不会信任已有结论。

在下方安装步骤定义 $py 后可复现。以下命令都不联网。

```powershell
& $py -m proof_forge check examples/encoded_sum.py
& $py -m proof_forge check examples/encoded_sum.py --candidates examples/encoded_sum_ai.json
& $py -m experiments.relations_review
& $py -m experiments.relations_review --extra
```

### AI 在哪些条件下有用

两组都是自建程序变体，未覆盖任意算法。每组在线对照都只对对应基线仍未知的程序请求一次 deepseek-flash。复跑在线组需显式加 --live，会将自建程序和目标发给模型，输出可能变化。

| 数据与口径 | 直接匹配 | 加仿射推断 | 完整离线 | 在线对照 |
|---|---:|---:|---:|---:|
| 首组 12 个正确程序 | 2 | 9 | 12 | 直接匹配后加 AI 得 7 |
| 后补挑战组 6 个正确程序 | 1 | 2 | 2 | 完整离线后加 AI 得 3 |

两组另有 4 个和 2 个错误程序，各组均全部重放。首组在实现前固定，范围集中于存储变换。第二组在第一组跑完后刻意增加难度，属于探索性实验。共请求 14 次，返回用量合计 3226 tokens。模型额外证明的挑战样本见 [求和函数](examples/encoded_sum.py) 与 [候选关系](examples/encoded_sum_ai.json)。模型提出了辅助变量的有限取值集合。v3.17 的通用范围分析已能补上这条线索，不据此推断普遍增益。

## v3.15 · 用题面检查解答

按下方步骤安装后，Windows 双击 **ProofForge.cmd**，或运行 `python -m proof_forge gui`（需要 Tk）。点击右上角的“试一试打家劫舍”，核对答案，点击“题意正确，开始验证”。演示全程离线。

1. 换成自己的题面和一个受支持的 Python 函数。可以再填一组已知答案，如 `[5,1,5]=10`。只使用可信的本地解答。
2. 点击“用 AI 理解题面”会把题面框的全部内容发送给 DeepSeek，可能计费。请勿在该框放密钥、隐私或解答。使用本机配置或环境变量 DEEPSEEK_API_KEY。也可以用离线菜单选择目标。
3. 核对输入范围、边界答案和题目限制。模型选择内置目标、参数并尝试摘录样例。中文解释和预期答案在本机由规则生成。模型可能漏掉条件或样例，特别是正负数、空输入和环形约束。只有确认后才验证。窗口使用内存中的规约，不会改写文件。若需要保存，可在终端运行下方第一条命令并交互确认。

```powershell
& $py -m proof_forge spec examples/rob.py --problem '一排房子不能选相邻两家，最多能拿多少钱，可以不拿' --out my_rob.toml
& $py -m proof_forge check examples/rob.py --spec my_rob.toml
& $py -m proof_forge check examples/cooldown.py
& $py -m experiments.scan_variants
```

新目标族允许在一行整数中自由选择若干项，两次选择之间至少跳过 0 至 3 项，最大化总和。[打家劫舍](examples/rob.py) 和 [任务冷却](examples/cooldown.py) 共用一个递推。列表循环支持等长、扁平的整数同时赋值，循环前的同时初始化限整数常量。v3.15 共 13 个菜单选项，模型不能增加验证规则。任意题面、环形排列、强制至少选一项的间隔问题均不在保证范围内。

## v3.14 · 用中文选择要求，验证列表算法

按下方安装步骤配置好 `.venv` 和 `$py` 后，在仓库根目录运行。把自己的单函数文件传给 `spec` 即可进入菜单，无需手写公式。示例已有同名规约，因此这里另存新文件。

```powershell
& $py -m proof_forge spec examples/profit.py --example '[7,1,5,3,6,4]=5' --out my_profit.toml
& $py -m proof_forge check examples/profit.py --spec my_profit.toml
& $py -m proof_forge check examples/profit_bug.py --spec my_profit.toml
& $py -m proof_forge check examples/kadane.py
```

第一步选 1，核对先买后卖、最多一次、下跌时可以不交易，再输入 y 保存。示例答案由题意独立计算。可重复给出 `--example`，冲突时拒绝保存。例子只能排除部分解释，不能唯一确定需求。也可用 `--goal '每2个得3分'` 等菜单目标直接预览。非交互模式须显式传 `--confirm` 才新建文件，已有文件不会被覆盖。

- 离线菜单提供一次股票交易、求和、最大值、两种最大连续子数组和，以及单整数分页、分组计分、余数和单败淘汰赛。对 [-5,-2]，要求非空段得到 -2，允许空段得到 0。股票按任意非空整数列表验证，包含负值。
- 列表模式仅接入 `check`。只读一个有限整数列表，在循环前初始化标量，非空目标可读首元素，使用一次 `for x in xs` 和末尾整数返回。循环内支持分支、整数运算及直接赋值形式的双参数 min/max。暂不支持任意下标、列表写入、嵌套循环和自定义调用。
- 用 [股票](examples/profit.py) 和 [Kadane](examples/kadane.py) 查看支持的写法。工具尝试至多 32 种变量与前缀统计量的对应关系，检查起点、任意下一项和最终结果。有限只读遍历保证终止。PROVED 对任意合法长度成立，依赖 Python 子集翻译、内置参考递推和 Z3。题意到递推的对应由人审查。v3.16 起可选择模型提议关系，默认离线。
- 若归纳失败，按长度寻找错误，默认及最大搜索长度为 8，`--bound` 可调低。候选反例必须经原 Python 和独立参考计算核对。超时或没有证据时保留 UNKNOWN。通过 `--json report.json` 查看各次归纳检查。

## v3.11 · 一个入口检查程序

首次安装需要 Python 3.12 或 3.13。在仓库根目录执行以下命令，前三个例子不联网。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$py = '.\.venv\Scripts\python.exe'
& $py -m proof_forge check examples/halve.py
& $py -m proof_forge check examples/tournament_bug.py --spec examples/tournament_contract.toml
& $py -m proof_forge check examples/rotate.py
```

| 结论和退出码 | 怎么理解 |
|---|---|
| PROVED · 0 | 合法输入下功能与终止性都已证。halve 每消耗两个单位获得三分 |
| DISPROVED · 3 | 淘汰赛输入 3，原 Python 与中间表示都返回 1，规约要求 2 |
| UNKNOWN · 1 | 如 rotate 的终止性已证，但目前无法推出最终位置。超时也保留未知 |
| 输入或检查错误 · 2 | 查看前置条件、输入语法、文件路径或重放冲突 |

### 检查自己的函数

把一个函数存成 solve.py，并在同目录写 solve.toml。以下示例适用于参数名为 n、每两件兑换三分的函数。old_n 表示最初的参数，result 是返回值。规约需要人确认。

```toml
[contract]
requires = "old_n >= 0"
ensures = "result == 3 * (old_n // 2)"
```

```powershell
& $py -m proof_forge check solve.py --json report.json --save-proof checked.toml
& $py -m proof_forge verify solve.py --spec checked.toml --proof-only
```

--spec 可另指定规约。--json 保存各阶段、失败义务、反例轨迹和耗时。仅 PROVED 会写出 --save-proof 指定的文件，验证时仍需重新检查。输出路径不可覆盖。--budget-ms 默认 15000，涵盖工作进程启动、求解、重放和可选请求。父进程启动与文件读写另计。默认采用自动边界探测与逐层符号搜索。

### 看一条额外线索怎样改变结论

```powershell
& $py -m proof_forge check examples/rotate.py --candidates examples/rotate_candidates.json
& $py -m proof_forge check examples/stairs.py --candidates examples/stairs_candidates.json
& $py -m proof_forge check examples/clock.py --spec examples/clock_weak.toml
```

rotate 和 stairs 使用 v3.8 存档的首条候选。前者补上循环位置和执行次数的关系，后者还需本地补上参数未改变的条件。clock 的手写线索会自动增加模 24 的约束。旧命令 verify 仍能单独测试原始线索。

check 先检查已有线索，尝试仿射等式、真实反例重放、整除和其他模板。只差退出条件时尝试步长或模板补强，只有终止性缺口时尝试更换度量。先完成证明或重放出错误就停止。不会把不同候选的部分结果拼成完整证明。

可选 --deepseek 与 --candidates 互斥。仅在本地未解决时，前者允许向 DeepSeek 官方接口发送去除注释的程序和规约，至多一次付费请求。标识符与常量仍会发送，请只使用获准外发的代码。优先读取 DEEPSEEK_API_KEY，Windows 可回退到当前账户的本机加密配置。外部回答仅作证明候选，不执行。接口异常或无效回答不构成反例。


## 能力和边界

- 用户提供一个 .py 文件和 [TOML 规约](examples/halve.toml)。可由 AI 根据题面提议支持范围内的规约，最终由人确认。
- 支持整数参数、赋值、分支、最多一个函数顶层 while、末尾返回整数。乘法至少一边为整数常量，整除和取模要求正整数常量。此整数模式不支持数组、递归、任意调用和嵌套循环。列表扫描见上方 v3.14。
- 循环检查初始化、保持性、退出正确性、度量非负和严格下降。所有检查依赖前端语义、规约和 Z3。局部反模型可能根本到达不了。原生重放只面向受支持的本地样例，子进程隔离不构成通用安全沙箱。
- AI 只负责提议线索。可用 --candidates 复核[离线回答](examples/batches_candidates.json)。付费采集入口与日常验证分开。详见[历史实验和命令](HISTORY.md)。

## v3.13 · 自动寻找真实错误

check 没能证明功能正确性时，先用源码和规约里的整数、相邻值以及常量乘积生成至多 64 组候选。跳过非法输入，中间表示每组最多执行 256 轮，探测阶段在输入之间检查 100 毫秒时限。发现可疑值后必须重放原程序。没命中才调用原有的增量符号搜索，从第 0 轮逐层检查到第 32 轮或耗尽预算。显式 --bound N 会关闭自动探测，按指定上限搜索。verify 的原有行为不变。

边界探测可能找到很深的错误，不保证反例最小，也不能证明程序正确。多参数目前只尝试相同值或单个参数变化，其余置零。JSON 的 boundary 记录试探数量和限额，search 区分 boundary 与 symbolic。两条路都没找到反例时，仍要通过完整证明才能判定 PROVED。

运行 python -m experiments.search_review 可离线复核新增的 4 个自建函数和 8 个错误变体。对每题穷举 0 到 4095 确认预期。单独边界命中 6/8，固定 8 轮命中 3/8，固定 32 轮命中 6/8，自动流程命中 8/8。4 个正确对照中自动流程证明 3 个、1 个未知。检查进程每题上限 5 秒。结果仅适用于这组样例，题型与前版有相似结构。

## v3.12 · 测试通过后还能找到错误吗？

在项目根目录用已安装依赖的 Python 运行，默认离线。导出路径须是新目录。前两条命令分别运行全量实验和导出一个边界错误。

```powershell
python -m experiments.mutations --details ../mutations.json
python -m experiments.mutations --export shipping_edge ../shipping-demo
python -m proof_forge check ../shipping-demo/case.py
python -m experiments.mutations --export billing_late ../billing-demo
python -m proof_forge check ../billing-demo/case.py
python -m proof_forge check ../billing-demo/case.py --bound 8
```

范围限于 [五个构造函数和 16 个单点变体](experiments/mutation_cases.py)。逐个运行全部 0 到 4095 的整数，用独立计算的期望值并核对规约，确认 2 个变体在这个域上等价，14 个有错。只有这 14 个进入检出率分母。框架仅运行内置样例，不接受第三方源码作为变体输入。

| 方法 | 检出的错误 | 10 个固定样例漏掉的 9 个中找回 |
|---|---:|---:|
| 10 个固定样例 | 5/14 | — |
| 64 个随机输入（种子 3812） | 10/14 | 5/9 |
| 64 个题目边界附近输入 | 14/14 | 9/9 |
| 单独有界搜索，深度 8 | 11/14 | 6/9 |
| check，深度 8 | 11/14 | 6/9 |

各方法每题耗时上限 5 秒，测试组另有样例数量上限。报告记录首次命中或停止时耗时。check 包含子进程启动和重放，其他方法计时开销不同。边界组使用人工提供的业务阈值。单次小样本结果不能外推为一般排名。

shipping_edge 只在 799 出错。billing_late 的错误要执行 13 轮才可见。v3.12 默认深度 8 未找到反例时返回 UNKNOWN，不能判为正确。事后把三道计费漏检题的深度改成 16，都找到并重放了真实反例，原成绩保持不变。详情见 [实验脚本](experiments/mutations.py)。

## v3.10 · 自动推断仿射等式

--auto --affine 用整数消元寻找能同时描述多个变量的线性等式。以 [halve](examples/halve.py) 为例，每轮 n 减 2、s 加 3，得到 3n + 2s = 3·old_n。结合 n ≥ 0 和退出时 n ≤ 1，推出 s = 3·⌊old_n/2⌋。度量 n 在每个执行步骤严格下降。

推断从一个合法初始点开始。每当求解器找到当前等式漏掉的初始点或后继点，就消去一个独立约束，扩大允许的状态集合。最多处理 32 个坐标（包括原参数快照）。候选还要接受常规筛选和独立验证。无法保证找出所有有用的不等式、同余或分段关系。

## 研究结果和复现

| 已见开发集 | 比较结果 | 结论范围 |
|---|---|---|
| v3.8 的 12 个 Python 程序，A 规约 | 基本模板 1/12，变化量模板 5/12，仿射扩展 6/12 | 从规约自动合成并验证功能与终止性。未使用模型回答 |
| v3.9 的 23 个公开整数关系系统 | 原符号 18/23，模型 10/23，原联合 19/23，仿射扩展 21/23，新联合 21/23 | 只检查归纳安全性，不能计入 Python 总正确性成绩 |

在 [ex23](experiments/sygus2016/ex23.sl) 上，模型曾补出旧模板遗漏的上界。看过这个结果后加入的仿射方法独立推导出 36y − z + c = 0。沿用同一批模型回答，在更强基线上没有新增解题数。以上属于已见数据复查，不能推断模型在新题上无用。[公开数据来源和许可](experiments/sygus2016/README.md)

```powershell
& $py -m experiments.affine_review --python
& $py -m experiments.affine_review
& $py -m experiments.affine_review --case ex23
& $py -m unittest discover -s tests -v
```

## 阅读路径

1. [前端](proof_forge/frontend.py) 和 [符号执行](proof_forge/symbolic.py) 将源码与规约变为数学模型。
2. [核心验证规则](proof_forge/core.py) 与 [反例重放](proof_forge/counterexample.py) 决定结论。
3. [候选搜索](proof_forge/synthesis.py) 与 [仿射等式](proof_forge/affine.py) 帮助寻找证明。
4. [公开基准适配器](proof_forge/invtrack.py) 使用独立的关系语义，保留非确定性。历史实验、模型采集和各版限制见 [HISTORY.md](HISTORY.md)。
