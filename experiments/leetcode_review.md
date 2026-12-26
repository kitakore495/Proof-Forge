# v3.21 · 真实算法题的证明边界

固定 v3.20（7124d0a）的验证器。只增加评估与研究代码。题目链接指向原始要求，函数均为自写，略去平台类包装，未提交平台。验证对象是给定 Python 子集、整数数学语义和人工拟定的规约，程序到公式的翻译、参考递推与 Z3 属于信任基础。没有证明运行时资源、复杂度或规约翻译本身。

## 主表

| 题目 | 主程序结果 | 依据或主要缺口 |
|---|---|---|
| [53 最大子数组和](https://leetcode.com/problems/maximum-subarray/description/) | 获证 | 非空连续段的最优值递推 |
| [121 买卖股票的最佳时机](https://leetcode.com/problems/best-time-to-buy-and-sell-stock/description/) | 获证 | 价格最低点与历史最大利润 |
| [198 打家劫舍](https://leetcode.com/problems/house-robber/description/) | 获证 | 至少间隔一项的最优选择 |
| [724 寻找数组的中心下标](https://leetcode.com/problems/find-pivot-index/description/) | 获证 | 从左到右首次命中 |
| [2270 分割数组的方案数](https://leetcode.com/problems/number-of-ways-to-split-array/description/) | 获证 | 只计右段非空的合法切分 |
| [面试题 17.10 主要元素](https://leetcode.cn/problems/find-majority-element-lcci/) | 获证 | 候选覆盖与重新计数 |
| [1688 比赛中的配对次数](https://leetcode.com/problems/count-of-matches-in-tournament/description/) | 获证 | 已比赛数与剩余队数守恒，未提供证明注解 |
| [1991 找到数组的中间位置](https://leetcode.com/problems/find-the-middle-index-in-array/description/) | 获证 | 与 724 同目标，改用递减的右侧和 |
| [1523 在区间范围内统计奇数数目](https://leetcode.com/problems/count-odd-numbers-in-an-interval-range/description/) | 未决 | 步长为二，预处理改变起点，归纳信息不足 |
| [2739 总行驶距离](https://leetcode.com/problems/total-distance-traveled/description/) | 获证 | 合并每次补油的消耗，无备用油时直接结算 |
| [2651 计算列车到站时间](https://leetcode.com/problems/calculate-delayed-arrival-time/description/) | 获证 | 无循环，输入上下界与模运算 |
| [1732 找到最高海拔](https://leetcode.com/problems/find-the-highest-altitude/description/) | 缺规约 | 需要所有前缀含空前缀的最大累计量 |
| [485 最大连续 1 的个数](https://leetcode.com/problems/max-consecutive-ones/description/) | 缺规约 | 需要连续满足条件的最大长度 |
| [2016 增量元素之间的最大差值](https://leetcode.com/problems/maximum-difference-between-increasing-elements/description/) | 缺规约 | 只要严格正差，无解返回 −1，不能套用 121 的 0 |
| [1749 任意子数组和的绝对值的最大值](https://leetcode.com/problems/maximum-absolute-sum-of-any-subarray/description/) | 缺规约 | 需要组合最大段与最小段两个方向 |
| [69 x 的平方根](https://leetcode.com/problems/sqrtx/description/) | 双重缺口 | 程序和平方界规约都需要非常量乘法 |
| [704 二分查找](https://leetcode.com/problems/binary-search/description/) | 双重缺口 | 列表与额外参数、动态下标、有序区间 |
| [11 盛最多水的容器](https://leetcode.com/problems/container-with-most-water/description/) | 双重缺口 | 双指针、可变乘积、对所有点对取最大 |
| [560 和为 K 的子数组](https://leetcode.com/problems/subarray-sum-equals-k/description/) | 双重缺口 | 字典更新、额外参数与前缀对计数 |
| [1 两数之和](https://leetcode.cn/problems/two-sum/) | 双重缺口 | 字典、下标对返回与唯一解前提 |
| [238 除自身以外数组的乘积](https://leetcode.com/problems/product-of-array-except-self/description/) | 双重缺口 | 可变列表、反向扫描与列表积规约 |

7 道历史开发题全获证。1991 与 724 同结构，单列 1/1。其余 13 道扩展题 2 道获证。合计 10/21。11 道有相应规约，其中 10 道获证，1 道未决。扩展题是有目的地挑选的边界测试，不能外推到整个平台。7 道中等题中获证的 53、198、2270 都是历史开发题。没有证据显示新中等题能普遍迁移。

没有合适目标时，先人工对照已支持的规约目录，再做整数或顺序扫描前端探测。缺规约表示通过该语法探测，没法表达完整目标。双重缺口表示还被前端拒绝。两类都没有运行替代规约，不计为求解器失败。首个报错之外还列出静态审查发现的障碍。不是对所有可能程序和数学编码的不可表达性证明。

## 改写与错误对照

- 724 改为 range(len(nums)) 和下标访问，触发 INPUT_ERROR。198 改为并行更新仍然通过。两个例子说明相同题意下仍需分别记录代码形式。
- 1523 步长为 2 的循环未决，闭式写法获证。包含替代解答时，至少有一个获证实现的题目为 11/21。这个数字不能替换主表。该题规约用截至上端点的奇数个数减去起点之前的奇数个数。闭式与规约很接近，不代表证明了迭代算法。
- 2739 主程序获证，逐次判断备用油的写法未决。初始主油为 m，第 j 次补油前至少需要 5 + 4(j−1) 升初始油。可补次数为备用量与 (m−1)//4 的较小值。最终行驶距离为初始主油加补入量后乘十。这个引理是人拟规约时的数学前提。
- 6 个错误变体全部被重放。724、2270、1688、1523、2739、2651 各改一处。2739 的析取后置条件没有自动提取单一 expected 值，但输入 [5,2] 的原函数返回 50，正确要求为 60。没有把语法拒绝或抽象反模型算作错误。

## AI 增量与事后复核

冻结的整数循环现场仅 1523 主实现、2739 展开实现。二者初始化、保持、度量下界、下降都通过，仅退出义务出现局部反模型。一次普通提示和一次附带选中不变量、度量及失败状态的提示，均使用 deepseek-flash。每例固定顺序，单次请求 40 秒，候选验证用同样的 15 秒、反例深度 8。两组各 0/2，不能估计一般收益。该实验检验局部反馈，没有给模型成对状态，也没有评估动作排序。模型建议不改变程序或规约。

1523 直接回答忽略了偶数起点需要前进一格，附反馈回答写对了偏移却使用规约语言不接受的条件表达式。2739 直接回答没有保持守恒，附反馈回答可归纳却仍放行不可能的退出状态。两例都有事后构造并通过全部义务的线索，说明当前语言中存在证明。见 [证明见证](leetcode_witnesses.py)。

[事后消融](leetcode_ablation.py) 将单个条件表达式展开为两支，重新解析检查，保留原始分数。1523 规范化后仍缺退出边界。将反馈线索与本地不变量、度量下降推出的候选下界合并后通过。纯符号法从两个固定增量推出相对各自初态的位移比例，合并同一边界也通过。单独任一条件都不足。2739 仍需区分备用油是否耗尽。这里所有新条件均重新检查。事后分析在看到回答后设计，不属于冻结的比较，也没有加入默认验证器。

## 复现

仓库根目录运行以下命令，默认不联网。按顺序为基线、离线模型回答、事后消融和补充证明。原始提议只作不可信数据解析，不执行模型代码。

```powershell
python -m experiments.leetcode_review
python -m experiments.leetcode_review --replay experiments/leetcode_proposals.jsonl
python -m experiments.leetcode_ablation
python -m experiments.leetcode_witnesses
```

[样本](leetcode_suite.py) 中每个函数有固定标识。基线逐行写出输入和配置的摘要以及检查结果。若需重新调用模型，先把第一条命令的全部输出以 UTF-8 保存到新文件，再显式指定 --baseline 文件路径与 --deepseek。仅使用可信的本地基线，运行会向提供方发送相关自写整数函数、规约和局部失败信息并可能计费。
