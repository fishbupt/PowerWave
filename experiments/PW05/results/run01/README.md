# PW05 首轮结果 · N5247B Simulator A.20.95.05

[采集报告](report.txt)来自用户运行 PW05 后提供的控制台摘要。依据[实验版本 23d5b04](https://github.com/fishbupt/PowerWave/commit/23d5b04e48e1ea8ada1d7666160d5eed124173cf)，测试为标准 CH1，端口 1 单源，−10 dBm，TERM10，零串扰，线性双端口。11 轮都通过 1e−4 判据，7 个 ACT 候选中仅 PRODUCT 通过。原始输入检查最大偏差 8.941e−9，ACT 复测差为 0，首尾单位校准一致。

## 可复现的输入输出关系

设 R、A、B 为本扫的原始 a1、b1、b2。g、r、t 依次为 ResponseTracking(a1)、ReflectionTracking(1,1)、TransmissionTracking(2,1)。d、s、l 分别为 Directivity(1,1)、SourceMatch(1,1)、LoadMatch(2,1)。以下运算均为复数运算。

- RESP 对每个接收机分别除以本接收机的 ResponseTracking。
- ACT 可用以下四式复现。方向性扣除项与原始反射波共用分母 g r。源匹配反馈取正号，非激励端返回波使用正向负载匹配。

```text
b1 = (A − d R) / (g r)
a1 = R / g + s b1
b2 = B / (g t)
a2 = l b2
```

- MATC 保持 ACT 的 a1，置 a2 为零，用完整修正的 S11、S21 分别乘以该 a1 得到 b1、b2。MATC_local 用回读的 S 和 ACT 入射波检查该步骤，避免将上游计算偏差归入匹配换算。

| 指标 | 报告中的最大残差 |
|---|---:|
| S 参数 | 1.54664e−7 |
| RESP | 1.05294e−7 |
| ACT | 5.58837e−8 |
| MATC | 5.85511e−8 |
| MATC_local | 3.53453e−8 |

S 参数取复数绝对差。波量误差按本扫原始入射波幅度归一化，单位不是 dB。这些数值体现软件模型的一致性，不能用来估计硬件功率测量精度。

## 候选模型核对

按[计划向量](../../plan.csv)与固定 Dummy DUT，取 R=1、A=0.25+0.125j、B=0.5−0.25j，逐点计算每个备选公式相对 PRODUCT 的最大复数差。最后一列只列出理论区分度最大的位置之一。报告没有逐点数据，无法据此确认实测最大残差的频点。

| 备选 ACT 模型 | 报告最大残差 | 与 PRODUCT 的理论最大差 | 理论对照点 |
|---|---:|---:|---|
| D_AFTER_R | 0.030578 | 0.03057804 | PHASE 2 GHz b1 |
| D_AFTER_G | 0.0437992 | 0.04379916 | PHASE 2 GHz b1 |
| SOURCE_MINUS | 0.106727 | 0.1067273 | PHASE 1 GHz a1 |
| LOAD_FROM_SR | 0.133252 | 0.1332515 | PHASE 1 GHz a2 |
| RX_LOCAL | 0.625 | 0.625 | CANCEL 1 GHz b2 |
| NO_G | 0.669899 | 0.6698991 | PHASE 1 GHz b2 |

以 CANCEL 为例，g=2、r=0.5、t=j，故 b1=A，b2=−jB/2。RX_LOCAL 预测 b2=B，两式的差为 |1+j/2|·|B/R|=0.625，与报告一致。

在仓库根目录核对归档摘要、阈值和理论模型差异。

```powershell
uv run python experiments/PW05/check_report.py
```

本次仅归档 report.txt，未提供 samples.csv 和 terms.csv，不能独立重算模拟器逐点残差。上述结论限定于测过的配置和候选模型，不确定内部实现的具体执行顺序。未验证反向激励、TERM8、双源、非零串扰，也不能由此确定真实 Guided Power Cal 生成各接收机响应跟踪项的过程。
