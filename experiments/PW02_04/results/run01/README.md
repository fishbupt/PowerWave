# PW02–PW04 第一次采集摘要

[summary.csv](summary.csv) 保存了用户从模拟器实验返回的 18 行分类结果。归档时统一了文本换行。实验方案对应提交 [316eb0b](https://github.com/fishbupt/PowerWave/commit/316eb0b814a566f9d90b53158e6d5a1648385e7e)。

按[采集方案](../../README.md)，目标为 N5247B Simulator、标准 CH1、TERM10、端口 1 单源、−10 dBm，源与负载匹配误差、方向性和串扰均为零。PW01 使用固件 A.20.95.05，本次仅收到摘要，无法从摘要独立确认实际固件、逐点误差项回读或残差。没有用合成数据补齐原始采样。

## 结论

在单项扰动范围内，ACT 的 a1、b1 和 b2 共用 ResponseTracking(a1) 作为尺度，b1 另受反射跟踪影响，b2 另受传输跟踪影响。MATC 的分类与 ACT 相同。RESP 的非比值波则各自使用对应响应跟踪。S 参数对跟踪项的依赖在三个模式下一致。

| 唯一改变的项 z | RESP 下呈 1/z 的波 | ACT 和 MATC 下呈 1/z 的波 | 三种模式下呈 1/z 的 S 参数 |
|---|---|---|---|
| ResponseTracking(a1) | a1 | a1、b1、b2 | 无 |
| ResponseTracking(b1) | b1 | 无 | 无 |
| ResponseTracking(a2) | a2 | 无 | 无 |
| ResponseTracking(b2) | b2 | 无 | 无 |
| ReflectionTracking(1,1) | 无 | b1 | S11 |
| TransmissionTracking(2,1) | 无 | b2 | S21 |

表中考察的是 H=(SDATA/RDATA)本轮 ÷ (SDATA/RDATA)基线。DIV 对应 1/z，ONE 对应 1。ACT 和 MATC 的 a2 在六轮都为 ZERO，说明修正波在本条件下为零，不能据此识别它的缩放规律。

## 如何复查

在仓库根目录执行以下命令，按预先定义的假设 A、B 比较摘要中的标签。也可追加另一份 summary.csv 的路径。

```powershell
uv run python experiments/PW02_04/check_summary.py
```

18 行共 144 个标签，其中 112 个 ONE、20 个 DIV、12 个 ZERO。两种假设对其中 132 个标签给出同一预测。判别信息来自余下 12 项，ACT 和 MATC 各 6 项。假设 A 在这两组中各命中 0/6，假设 B 各命中 6/6。两种模式在零负载匹配下得到同样的分类，不能当作两个独立实验。摘要核对无需连接模拟器，也不会重新拟合逐点数据。

## 下一步验证

设 g=ResponseTracking(a1)、r=ReflectionTracking(1,1)、t=TransmissionTracking(2,1)。以共同原始数据和单位跟踪为基线，若各项可分离，则 ACT 的 a1、b1、b2 相对系数分别为 1/g、1/(gr)、1/(gt)。本次每轮只改变一项，未验证乘积关系。

优先加入 g=2、r=0.5、t=j 的联合测试。上述模型预期三路相对系数依次为 0.5、1、−0.5j。其中 b1 提供抵消对照，b2 同时检验幅度和相位。后续再加入复数的方向性、源匹配和负载匹配项，以区分不同修正顺序。
