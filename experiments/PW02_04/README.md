# PW02–PW04 · 非单位跟踪误差项

**目标**　在固定原始波量的情况下，区分两个可能的 ACT 计算方式。假设 A 对各接收机分别使用 ResponseTracking。假设 B 用 a1 的 ResponseTracking 确定绝对尺度，再借助 ReflectionTracking 和 TransmissionTracking 计算 b1、b2。允许实际数据表现出混合行为。下文保留采集前的假设与判据。

## 首轮结果

[采集摘要与分析](results/run01/)中，ACT 的 6 个区分项全部支持假设 B，MATC 的 6 个区分项也得到相同结论。仅有分类摘要，尚缺逐点原始数据。可在仓库根目录运行 `uv run python experiments/PW02_04/check_summary.py` 复查两种假设的标签差异。

## 执行

在仓库根目录使用 Python 3.10+ 和 uv。先运行离线检查，在线采集仅在安装了 Keysight IO Libraries 的 Windows 模拟器主机上执行。使用 N5247B Simulator 的全新标准 CH1，关闭校准，使用默认内部触发，确保无平滑、端口延伸、夹具仿真或接收机调平。目标固件为 PW01 使用的 A.20.95.05，实际版本写入 run.json。

```powershell
uv run python experiments/PW02_04/test_tracking.py
uv run --with pyvisa python experiments/PW02_04/run.py --sim
```

默认 VISA 为 `TCPIP0::127.0.0.1::hislip0::INSTR`，可追加 `--visa "本机模拟器地址"`。脚本会在首次写入前检查机型、模拟器专用查询和校准开关。脚本会更改 CH1 和全局 Dummy DUT、关闭模拟噪声，创建八条测量和一个唯一命名的 PT 校准集。它只写入本次创建的校准集，不执行 Preset。成功结束时跟踪项恢复至 1，通道停在 ACT、Hold，其他设置不会自动恢复。如果采集中断，保留现场和已采集的数据。重新采集请使用新的未校准会话。

结果保存在 `experiments/PW02_04/runs/时间戳_PT编号/`。**先看 summary.csv 的 18 行**。复算只需要同一轮的 samples.csv 与 terms.csv，无需 PyVISA。

```powershell
uv run python experiments/PW02_04/run.py --replay "experiments/PW02_04/runs/替换为实际目录名"
```

## 控制变量

- 同一份 [tracking.s2p](tracking.s2p) 覆盖 1–2 GHz 的 11 个等间距点，50 Ω，端口 1 激励 −10 dBm。S11=0.25+0.125j，S21=0.5−0.25j，S12=0.125j，S22=−0.125+0.1j。保留非零的 b1 和 b2，避免分母为零。这里的 S2P 是模拟器输入，在改变跟踪项后，修正 S 参数可以随之改变。
- 使用 Full 2P+、TERM10。方向性、源匹配、负载匹配及串扰置于单位校准默认值 0。BASE 和 END 的全部跟踪项为 1。中间六轮各改变一项，其余跟踪项保持 1。双向跟踪项、匹配项、方向性及串扰共 16 项逐频回读。刻意独立改变通常相互关联的项，用于识别固件依赖关系，不能用作真实仪器校准。
- 每轮顺序为 RESP、ACT、MATC、ACT 复测，共 32 次完整单扫。每次记录四个 S 参数和以端口 1 为源的 a1、b1、a2、b2 的 RDATA 与 SDATA。先还原上一轮的系数，再切换至下一轮。保存校准集后关闭并重开修正，若其他项发生联动则停止，检查 terms.csv 的 set 和 read。
- 每轮按频率递增注入 1、2、0.5、j、−j、0.8、1.2、0.8+0.3j、0.7、1.3、0.7+0.2j，见 [plan.csv](plan.csv)。每个频点均与相同频率的 BASE 比较。可用 `uv run python experiments/PW02_04/model.py` 重建输入和计划表。

| 轮次 | 单独改变的项 | 重点看哪些列 |
|---|---|---|
| PW02_a1 | ResponseTracking(a1) | ACT 的 b1 与 b2 是否同时随 a1 改变 |
| PW02_b1 | ResponseTracking(b1) | 对比 RESP、ACT 的 b1 |
| PW02_a2 | ResponseTracking(a2) | 检查非激励端的影响，零波不判定乘除关系 |
| PW02_b2 | ResponseTracking(b2) | 对比 RESP、ACT 的 b2 |
| PW03 | ReflectionTracking(1,1) | 对比 S11 与 ACT 的 b1 |
| PW04 | TransmissionTracking(2,1) | 对比 S21 与 ACT 的 b2 |

## 读数与判据

令 z 为当前跟踪项。每个测量参数独立计算复系数 H=(SDATA/RDATA)本轮 ÷ (SDATA/RDATA)基线。分子和分母中的每一对数据取自同一次扫描，消除扫描间公共相位变化。保留绝对复数缩放信息，以便识别 a1 和 b1 同时缩放的情况。

| 标签 | H 的候选值 | z=2 的变化 | z=j 的相位变化 |
|---|---|---:|---:|
| ONE | 1 | 0 dB | 0° |
| MUL | z | +6.0206 dB | +90° |
| DIV | 1/z | −6.0206 dB | −90° |
| CONJ_MUL | conj(z) | +6.0206 dB | −90° |
| CONJ_DIV | 1/conj(z) | −6.0206 dB | +90° |
| MAG_MUL | abs(z) | +6.0206 dB | 0° |
| MAG_DIV | 1/abs(z) | −6.0206 dB | 0° |

单个候选在 11 个点的最大复数绝对残差 ≤ 1e−4 时才匹配。阈值为本实验设定。ZERO 表示基线及该轮的修正波全为零，无法识别乘除。OTHER 表示七个候选均不符合，AMBIGUOUS 表示存在多个匹配。CHECK 表示原始量过小、幅度漂移、ACT 重复性或结束基线异常等情况，先排查再推断。开始基线的 DUT 映射、采集完整性或 CalSet 回读不符合条件时拒绝输出新判断。

### 假设对照

下表仅展示所有相关项都采用除法时的 **ACT 模式预测**。如果系数采用乘法或其他方式，先看对应列是否变化，再通过标签区分运算。MATC、RESP 和四个 S 参数也分别拟合，不预设计算路径。

| 改变项 | 假设 A 下 a1 / b1 / b2 | 假设 B 下 a1 / b1 / b2 |
|---|---|---|
| PW02_a1 | DIV / ONE / ONE | DIV / DIV / DIV |
| PW02_b1 | ONE / DIV / ONE | ONE / ONE / ONE |
| PW02_b2 | ONE / ONE / DIV | ONE / ONE / ONE |
| PW03 | ONE / ONE / ONE | ONE / DIV / ONE |
| PW04 | ONE / ONE / ONE | ONE / ONE / DIV |

PW02_a2 是附加对照。TERM10 和零负载匹配时，ACT 的 a2 可能恒为零。此处无法证明非零负载匹配、TERM8 或多源激励时的行为。识别结果只说明当前工况下的输入输出依赖，完整公式仍需联合非零失配的独立验证。

## 结果文件与来源

| 文件 | 内容 |
|---|---|
| summary.csv | 6 轮 × 3 模式的判别表 |
| gains.csv | 可计算的逐点复系数 H |
| residuals.csv | 每个候选的最大复数残差 |
| samples.csv | 包含首尾基线和 ACT 复测的 2816 行复数输入与输出 |
| terms.csv | 8 轮的 1408 行误差项设定和回读 |
| run.json | 型号、固件、测试设置和校准集名 |
| io.txt | 本地排障日志，可能含仪器序列号及本机路径，默认忽略 |

实际采集数据按运行目录保存，公开提交前先核对内容。测试脚本使用临时目录和两套人工构造的响应，不产生模拟器实验结论。已归档的采集摘要与离线合成数据分开管理。

参考 Keysight [CalSet 与 ETERM 设置](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Sense/CorrCset.htm)、[修正模式](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Sense/Sense_Correction.htm)、[模拟器](https://helpfiles.keysight.com/csg/NA520xA/S0_Start/Simulator.htm)。
