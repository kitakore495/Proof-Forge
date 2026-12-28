# Proof Forge · 证明工坊

给一个受支持的 Python 函数和一份确认过的规约，检查它是否对所有合法输入都能终止并给出正确结果。默认离线，AI 可选。v4.7 支持用同一份规约验证历史位置字典和受限双循环枚举。见[配对验证与 AI 覆盖实验](experiments/v47.md)及[布尔扫描与跨来源评估](experiments/v46.md)。

**[研究设计与实测](RESEARCH.md)　·　[历版功能与用法](HISTORY_V3.md)　·　[早期版本](HISTORY.md)**

## 第一次运行

Python 3.12 或 3.13。以下命令在仓库根目录用 PowerShell 执行。安装依赖后，示例都可以离线运行。输出文件必须使用新路径。

```powershell
python -m venv .venv
$py = '.\.venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
& $py -m proof_forge --version
& $py -m proof_forge check examples/odd_interval.py --json odd.json --html odd.html --save-proof odd.toml
& $py -m proof_forge check examples/odd_interval.py --recheck odd.json
```

打开 odd.html，展开每次失败的状态。odd.json 保存复查需要的候选集合、反模型与最终证明。odd.toml 可作下一次验证的线索。复查时应提供原始程序和原始规约，工具会核对内容指纹。指纹用于发现拿错文件，不提供签名或来源认证。

## 三种结果

| 命令中的文件或参数 | 退出码 | 结论 |
|---|---:|---|
| [odd_interval.py](examples/odd_interval.py) | 0 | PROVED。对满足[原规约](examples/odd_interval.toml)的整数输入，功能与终止性获证 |
| [tournament_bug.py](examples/tournament_bug.py) 加 `--spec examples/tournament_contract.toml` | 3 | DISPROVED。输入 3 在原 Python 中重放，实际为 1，要求为 2 |
| [phase_step.py](examples/phase_step.py) | 1 | UNKNOWN。局部反模型未确认可达，当前有限候选集合不足 |
| 输入不受支持、规约输入域为空或检查异常 | 2 | 没有可用证明，应检查诊断 |

UNKNOWN 还可能来自超时或搜索轮次上限。反例搜索有界，没找到错误不能推出正确。输入程序必须可信，原生重放子进程不构成安全沙箱。

## 看一次 AI 究竟补了什么

```powershell
& $py -m proof_forge check examples/phase_step.py --json local.json
& $py -m proof_forge check examples/phase_step.py --recheck local.json
& $py -m proof_forge check examples/phase_step.py --candidates examples/phase_step_ai.json --json assisted.json
& $py -m proof_forge check examples/phase_step.py --recheck assisted.json
```

前两条预期退出码为 1。第二条复查的是固定基础和度量下，现有候选的任何组合都不够。第三条引入[真实归档回答](examples/phase_step_ai.json)，其中 `code == (2 + 3 * (old_n - n)) % 8` 把剩余次数和当前相位联系起来。验证器独立证明这个关系。

当报告显示“不可删冲突”，可以在 HTML 中查看每一条记录的作用。假设两条记录已经排除了所有组合，去掉第一条，可能只用基础关系就能满足第二条。去掉第二条，可能加一个等式就能满足第一条。这两种组合都只通过了部分检查。程序仍为 UNKNOWN。详见[冲突实验](experiments/conflict_review.md)。

- `--candidates FILE` 读取本地 JSON 数组。整数候选包含 invariant 和 rank。若整份回答失败，仍可从合法的顶层合取项中筛选组合。
- `--deepseek` 允许检查时最多一次模型请求，可能计费。整数模式仅在本地未证时发送清理后的程序与规约，适用时附本地推断的基础、度量、候选关系与冲突状态。先检查材料能否外发。配置方法见[提供器](proof_forge/provider.py)。
- `--classic` 停用 v4 整数关系组合，供历史对照使用。`--budget-ms` 设置整个检查进程的时限。默认 15000，外部模型可能需要更长时间。
- `--recheck` 不调用模型。整数证明重新生成验证条件，有最小性声明时还会复核其下界。对候选耗尽报告复查限定范围内的不足结论，如有冲突组也会逐条验证删除见证。列表报告先核对原目标。前缀关系须直接通过归纳，失败时不再替换证据。其余列表模式按目标重新求证。其他未知和错误反例请重新执行 check。

## 如何验证带字典的算法

[力扣 560 的自写解答](examples/subarray_sum.py)统计和为 k 的非空连续子数组。给空前缀一次初始计数，再逐个累加前缀和。前缀和中后项减前项等于 k 的有序下标对，与目标子数组一一对应。

```powershell
& $py -m proof_forge check examples/subarray_sum.py --json pairs.json
& $py -m proof_forge check examples/subarray_sum.py --recheck pairs.json
```

[配对规约](examples/subarray_sum.toml)中 `stream` 可选原元素 `value` 或含初始零的前缀和 `prefix_sum`，`match` 支持后项减前项等于参数 `difference`、和等于参数 `sum`、相等 `equal`。仅统计下标 i < j。相等模式只有一个列表参数。验证在本地完成，支持单个整数频次字典和一次顺序扫描。详见[语义、限制与实验](experiments/v44.md)。

## 模型可以只给一条数学线索

下面的例子将最大子数组和的状态编码在整数中。第一条命令预期 UNKNOWN，第二条加载归档模型回答后获证，第三条从源码和原规约复查。三条都离线运行。

```powershell
& $py -m proof_forge check examples/packed_tail.py --bound 0
& $py -m proof_forge check examples/packed_tail.py --bound 0 --candidates examples/packed_tail_ai.json --json packed.json
& $py -m proof_forge check examples/packed_tail.py --recheck packed.json
```

前缀扫描可使用 `{"features":["(t - 10) // 3"]}` 这样的候选文件。显式选择 `--deepseek-features` 时，本地未决后可向 DeepSeek 发送程序和目标，至多一次付费请求。原有 `--deepseek` 仍请求完整关系。详见[隐藏表达式实验与局限](experiments/v43.md)。

## 同一道题，换个写法还能证明吗

```powershell
& $py -m proof_forge check examples/split_choice.py
& $py -m proof_forge check examples/clipped_tail.py
```

[打家劫舍](examples/split_choice.py)分别记录选与不选的收益，[最大子数组和](examples/clipped_tail.py)把负后缀截成零。两个例子都可以离线获证。前缀扫描支持返回两个整数表达式的 min 或 max。详情见[六个程序、六个错误变体和反模型复用实验](experiments/v42.md)。

## 能处理哪些程序

| 程序形式 | 规约与样例 | 主要边界 |
|---|---|---|
| 整数分支、单个顶层 while | [批量交付](examples/delivery_batches.py)、[数字根](examples/digital_root.py) | 数学整数，常量乘法和正整常量除模。v4 组合搜索只在已有归纳和终止证明、仍缺退出证明时启动 |
| 只读列表的前缀统计、极值、首次命中、组合计数 | [两种乘积符号解法](examples/product_flags.toml)、[多条件计数](examples/larger_count.toml) | 受支持的扫描结构和表达式 |
| 整数频次字典配对 | [和为 k 的子数组](examples/subarray_sum.py) | 缺键读零、整数键值、顺序赋值、返回计数 |
| 有序区间查找 | [二分查找](examples/binary_search.py) | 非降序列表、固定整数目标，不证明时间复杂度 |
| 两轮候选与频率统计 | [模式和案例](HISTORY_V3.md) | 有限的摘要和状态关系模板 |

使用 `python -m proof_forge spec --help` 查看规约向导，或 `python -m proof_forge gui` 打开桌面入口。向导只覆盖部分目标。题意到数学规约的转换仍需人工确认。可信基础包括子集解析、数学模型、各类归纳规则和 Z3，复查使用同一套实现。

## 验收与代码入口

```powershell
& $py -m unittest discover -s tests -v
& $py -m experiments.v4_review regression
& $py -m experiments.v4_review classic
& $py -m experiments.v4_review current
& $py -m experiments.v4_history
```

从 [check](proof_forge/check_cli.py) 进入[主流程](proof_forge/pipeline.py)。[候选生成](proof_forge/vocabulary.py)和[组合搜索](proof_forge/composition.py)提出猜想，[验证条件](proof_forge/core.py)决定结论，[复查](proof_forge/recheck.py)从源文件重建证据。旧实验固定使用其原有基线。
