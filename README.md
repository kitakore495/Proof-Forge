# Proof Forge · 证明工坊

把一段受限 Python 函数和人工确认的规约交给验证器。程序先从 AST 构建整数状态转移，尝试寻找循环不变量和终止度量，再由 Z3 独立检查。线索可以来自模板、离线模型回答或人工。验证失败时，系统尝试重放实际错误输入。

## 先跑三个例子

在仓库根目录运行。首次使用需要 Python 3.12 或 3.13 和依赖。以下演示不需要 API。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$py = '.\.venv\Scripts\python.exe'
& $py -m proof_forge verify examples/halve.py --auto --affine
& $py -m proof_forge verify examples/tournament_bug.py --spec examples/tournament_contract.toml --auto --affine
& $py -m proof_forge verify examples/clock.py --spec examples/clock_weak.toml
```

| 结果 | 例子 | 对用户意味着什么 |
|---|---|---|
| PROVED · 0 | 每消耗 2 个单位获得 3 分 | 在建模假设下，对所有合法输入，函数终止并满足给定规约 |
| DISPROVED · 3 | 淘汰赛把奇数支队伍向下取整 | 输入 3 时实际返回 1，规约要求 2。原程序和中间表示都重放了错误 |
| UNKNOWN · 1 | 时钟只给了非负性 | 已证终止，缺少同余关系。有限搜索没有找到程序错误，无法下正确性结论 |

非法输入、空前提或检查异常请见诊断和退出码 2。--verbose 查看中间表示和验证条件。--proof-only 关闭反例搜索及重放。--save-proof 可把自动生成且已通过的线索保存到新 TOML 文件，供 verify --spec 重新验证。

## 能力和边界

- 用户提供一个 .py 文件和 [TOML 规约](examples/halve.toml)。目前不从自然语言题面自动确定规约。
- 支持整数参数、赋值、分支、最多一个函数顶层 while、末尾返回整数。乘法至少一边为整数常量，整除和取模要求正整数常量。不支持数组、递归、任意调用和嵌套循环。
- 循环检查初始化、保持性、退出正确性、度量非负和严格下降。所有检查依赖前端语义、规约和 Z3。局部反模型可能根本到达不了。原生重放只面向受支持的本地样例，子进程隔离不构成通用安全沙箱。
- AI 只负责提议线索。可用 --candidates 复核[离线回答](examples/batches_candidates.json)。付费采集入口与日常验证分开。详见[历史实验和命令](HISTORY.md)。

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
