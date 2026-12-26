# Proof Forge · 证明工坊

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
- frontend.py 检查 AST 并转换，ir.py 定义结构，interpreter.py 按顺序执行，inspect_cli.py 展示结果。命令不会导入或执行源文件，仅在测试中调用仓库自带的可信参考函数。循环轮数限制不能替代内存、时间等资源隔离。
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
