# PW06 首轮 Simulator 观测

[终端汇总](report.txt) 来自 N5247B Simulator A.20.95.05，CalSet P620394B1BFB，运行脚本版本 [8dd785c](https://github.com/fishbupt/PowerWave/tree/8dd785c9a5864d3010c85ee5bea51333ab9f8685/experiments/PW06)。标准 CH1，端口 1、2 逐次激励。条件、误差项和测试向量见[实验说明](../../README.md)。此处归档用户粘贴的在线报告部分，未收到逐点原始扫描文件。

| 检查 | 观测 | 判读 |
|---|---|---|
| TERM10 与按校准开关项重建的 8 项 | 11/11，S10 最大 2.63e-7，rebuilt8 最大 1.73e-7 | 在校准假设下，两条路径吻合 |
| 按 TERM8 实际四波复算 SDATA | 5 个有数值的点，最大偏差 1.59e-5 | 这些点与四波公式相符，但开关项偏差很大 |
| 其他 6 点 | 4 个激励相关，2 个 SDATA 无效 | 不可用于验证同一 DUT |
| 固定终接下的跨模型对照 | 11 点 switch 偏差均在 7.42 至 10.1 之间 | 保留 SIM INCONCLUSIVE |

## 可检验的解释

假设每个激励状态下两路原始参考波的复比值均为 1。分别将正向的 $a_0^F$ 和反向的 $a_3^R$ 归一化为 1，则 $a_3^F=a_0^R=1$。于是

$$
\Gamma_F^{raw}=1/S_{21M},\qquad \Gamma_R^{raw}=1/S_{12M}.
$$

UNITY 的两个校准开关项均为零。原始 $S_{21M}=0.65-0.20j$，$S_{12M}=0.12-0.04j$，对应比值模分别为 1.4704 和 7.9057。取较大的偏差得到 7.91。单位误差盒下，两列 DUT 入射波均为 $(1,1)^T$，矩阵秩为 1。此时不能唯一恢复 DUT 的四个 S 参数。近奇异求逆可能输出极大的数，具体数值不作拟合目标。

在仓库根目录运行下列命令可用合成向量复现假设预测。

```powershell
uv run python .\experiments\PW06\diagnose.py --summary
```

按报告的三位有效数字，假设预测的 switch 命中 11/11，预测的 S8 偏差命中 5/5 个可解点。另外 6 点的预测矩阵秩为 1。这些结果支持该解释。原始波的复比值还需要在采集机回放确认，不能从汇总值唯一反推。

## 原始数据核对

```powershell
uv run python .\experiments\PW06\diagnose.py P620394B1BFB
```

也可传入包含 run.json 和 scans.jsonl 的目录。脚本不访问仪器，不改写原报告。

- refF、refR 显示第一次 TERM8 扫描的 $a_3^F/a_0^F$、$a_0^R/a_3^R$。ref_err 是两次 TERM8、两个方向相对复数 1 的最大绝对偏差。both_refs_near_one 统计偏差不超过 1e-4 的频点数。
- sep 是两次 DUT 入射矩阵的归一化行列式 $|\det A|/(\|A_F\|_2\|A_R\|_2)$ 的较小值。低于 1e-5 时本诊断保守跳过求逆。即使 SDATA 已无效也先检查输入。原实验的判据和结果不变。
- four_wave 比较实测四波经 8 项修正后与 TERM8 SDATA 的差异。effective10 将测得的两个开关比值代入同一误差盒，重新换算 10 项，再对相同波比值修正。这是代数交叉检查，不能用这组随数据重算的系数替代原 CalSet。
- CALC_FIT 表示同一输入下两条复算路径均与 TERM8 SDATA 吻合，且原始波比值和重复性通过。original 是此前的逐点对照结论。两者可以同时是 CALC_FIT 和 INCONCLUSIVE。
