# 同一份四端口校准下的单源与真差分激励对照实验

**首轮 Simulator 采集完成。单端对照通过，真差分算法仍无法判定。** 目标环境为 Keysight N5247B 四端口 Simulator、A.20.95.05、标准 S 参数通道 CH1、初始请求 TERM10。下文区分首轮观测与合成网络的理论预测。手动实验不要求运行 Python，不改动 PW01～PW05 的校准集。

核心问题是，固定四端口 CalSet 和 DUT 后，从逐端口激励切换到双源同时激励，RESP、ACT、MATC 对同一组接收机数据的作用有何变化？

**最快的判断方法**是先看 1 GHz 两路输出是否从反相变为同相，再看 1.5 GHz 的负载修正量。前者检查模拟器是否真正表现出双源叠加，后者检查修正。两路输出改变本身不能证明修正算法改变。

## 首轮观测与离线定位

[首轮终端报告](experiments/true_mode/results/A209505_TMC85DB81830/report.txt) 来自 N5247B Simulator A.20.95.05 的 CH1，使用同一份 Full 4P+ CalSet `TMC85DB81830` 和下文的五点 DUT。本次仅归档用户提供的汇总，原始复数和通信日志留在采集电脑上。报告由 [7bb18af 版本](https://github.com/fishbupt/PowerWave/tree/7bb18aff0a9e0effcd27785a4fa6db95c5aeac32/experiments/true_mode) 生成。

- STD、SE、SE10、BACK10 均为 TERM10，控制项通过。仅建立 BAL-BAL 拓扑时没有观察到模型切换。两次开启 BPOR1 真模式后均首次读到 TERM8。第一次关闭后 BACK 仍为 TERM8。第二轮从 TERM10 关闭时也观察到 TERM8，显式重设后 BACK10 恢复。
- TM10 四次均回读 TERM10，SDD21 四次均被标为无效，MATC 的四条接收机 SDATA 也被标为无效。旧版每次校验整条五点曲线，任一点异常、长度不符或 SCPI 拒绝均可触发标记。仅凭汇总无法确定坏点个数和位置。
- F0 的两路在输入侧互相独立，输出为 B = 0.45 a1、D = 0.45 a3。理想差模下 D1/B1 = −1，理想共模下 B3/D3 = +1。TM、TM10 的 ACT 都给出 (0, 0)，F1 也都为 (0.2, 0.4)，符合逐端口激励特征。由此无法确认当前接收机读数反映了同一次双源激励。TM 的 F2 和 F4 异常值不用于推导功率波公式。
- [Keysight iTMSA 的 Receiver Measurements](https://helpfiles.keysight.com/csg/NA520xA/Applications/iTMSA.htm) 说明 BAL1 的差模、共模非比值测量分别选 Source Port 1、3。此处需要进一步核实模拟器和当前 b2、b4 测量定义是否表现出对应的叠加关系。

在原采集电脑的仓库根目录执行以下只读诊断。也可将 CalSet 名称换成本次运行目录。脚本不连接仪器，不改动现有文件。

```powershell
uv run python .\experiments\true_mode\diagnose.py TMC85DB81830
```

[诊断脚本](experiments/true_mode/diagnose.py) 从 events.jsonl 对照 ACT 的 RDATA、SDATA。每个括号依次为 D1/B1、B3/D3。按 F0 和 F1 四个复比值与理论值的绝对偏差均不超过 0.02 作初筛，标签只描述数据特征，不改变原报告的有效性判定。

| 观测 | 优先排查 |
|---|---|
| TM 的 RDATA 和 SDATA 都是 SE_LIKE | 检查源索引、接收机定义及 Simulator 双源叠加，暂缓拟合修正公式 |
| RDATA 为 DM_CM_LIKE，SDATA 为 SE_LIKE | 原始读数出现预期叠加，检查修正后数据和测量映射 |
| OTHER 或 UNAVAILABLE | 检查幅相、分母、缺失数据及拓扑 |

脚本还会对照方程显示值和复算分母。对无效曲线，仅在本地 io.txt 与事件中的选择顺序、查询类型和有效数据匹配时才报告异常点或 SCPI 错误码。缺少 io.txt 仍可查看比值。通信日志可能包含本机路径，无需公开。

## 自动验证（推荐）

在独立的 Windows 四端口 N5247B Simulator 中，从默认未校准 CH1、单窗口、仅 S11、内部触发开始。已有手动实验请先保存并回到该初始状态。使用本机 Keysight IO Libraries 和 uv，在英文路径下的仓库根目录执行：

```powershell
git pull --ff-only
uv run experiments/true_mode/auto_verify.py --sim
```

**只运行这一条采集命令，无需先运行 setup_traces.py，也不用手动切换。** 默认地址为 `TCPIP0::127.0.0.1::hislip0::INSTR`，可用 `--visa` 指定其他本机 HiSLIP 编号。脚本只面向模拟器。若首次 iTMSA 触发 IFMUX Cal，按固件提示完成后重启，再用新 CH1 运行。脚本不执行 Preset。它会加载本仓库的五点 Dummy DUT、关闭噪声、新建一份 Full 4P+、配置九个误差项及窗口，正常结束时留在单端 ACT、Hold。保留原有校准集，原通道及全局设置不会自动恢复。

**混合模式数据读取。** SDD21、SCC21 只查询 `CALC1:DATA? SDATA`。N5247B Simulator A.20.95.05 的一次 SE / RESP 采集中，SDD21 的五点 SDATA 已返回，随后 RDATA 查询没有返回值，同一时段仪器记录了 105（Requested data not available）。混合模式控制项只需要 SDATA。STD 的单端 S 参数及各组 B、D 接收机仍读取 SDATA 和 RDATA，方程迹线读取 FDATA。若旧版在这里等待，先结束旧采集，恢复默认未校准 CH1 后再用新版重新运行。

### 先看误差模型何时变化

首轮回读确认了模型变化，见上文。原交互版在单扫前检查 TERM10，并把它写死在打印信息中。本版按实际回读显示。自动版在建立校准集前请求一次 TERM10，随后先按仪器自身的状态完成下列四组。每组都按 RESP、ACT、MATC、ACT 复测（ACT2）完成四次单扫，每次等 `*OPC?` 后在暂停状态读数。

| 阶段 | 固定同一份 CalSet 的操作 | 排查目标 |
|---|---|---|
| STD | 只建普通 S 和 B、D 单端接收机迹线 | 检查四端口基础修正及 S4P |
| SE | 移除本脚本临时创建的标准测量，配置 BAL-BAL，True Mode 关 | 检查平衡拓扑和迹线建立的影响 |
| TM | 两个平衡端口均打开 True Mode，正向读取差模和共模 | 检查激励切换、接收机映射和修正 |
| BACK | 关闭 True Mode，重复 SE | 确认误差模型和波量能否恢复 |

[自动采集](experiments/true_mode/auto_verify.py) 在关键配置命令、波模式选择、单扫前后、迹线选择及连续扫描切换时读取 `SENS1:CORR:MOD?`。报告中的命令表示**首次观察到变化的检查点**，无法据此证明固件内部的触发原因。以 CalSet 名称、九项系数、两端 True Mode 状态、端口映射、WAVE 和修正开关回读核对条件。每组平衡测量结束短暂恢复连续扫描再置 Hold，检查手动界面显示时机，连续扫描数据不参与复算。

- 单扫中模型或关键状态改变时，标记原记录并重新单扫一次。若仍不稳定则不用于判定。Keysight [Correction 命令说明](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Sense/Sense_Correction.htm) 提醒从 10 项切换到 8 项后，Hold 中的旧数据可能不准确。
- 若采集时观察到 TERM8，保留原始轮次，再追加 SE10、TM10、BACK10。每组在设置激励后尝试写 TERM10。后缀 10 表示请求值，实际值看回读。脚本从不主动设置 TERM8，不拟合八项算法。
- 若模型回读始终是 TERM10，但界面仍显示 8 项，请保留对应通道、选中迹线和 Correction Methods 的截图。此时 SCPI 和界面的差异仍需排查。

### 结果与回放

运行后直接复制终端的汇总，或查看 `experiments/true_mode/runs/<时间戳_随机码>/report.txt`。无需手动读 Marker。优先看模型变化行、各组的四次模型回读、控制项和最后的 ACT 比较结果。

| 输出 | 说明 |
|---|---|
| `report.txt` | 模型转变、ACT 重复误差、各频点结果和跨组对照 |
| `states.csv` | 各动作后的模型检查点，按执行顺序排列 |
| `observations.csv` | 各次尝试的分子、分母 RDATA 和 SDATA 复数、复比值、条件预测及屏幕方程偏差 |
| `events.jsonl` | 含 S 参数、接收机读数、状态和误差项的离线回放输入 |
| `share.zip` | 以上四个文件的本地压缩包，未包含 `io.txt`。公开前仍应检查内容 |
| `io.txt` | 本机排错用完整 SCPI 过程，可能含机器路径，不提交 |

[分析程序](experiments/true_mode/analyze.py) 使用同一次单扫的复数 SDATA。两列分别采用 D1/B1 和 **B3/D3**，后者与手动表中 SE3、CM 的 D/B 互为倒数，避开 1 GHz 零分母。F0、F1 列直接显示 ACT 比值。F2、F4 显示 MATC 与 ACT 两个比值之商，F3 显示 RESP 与 ACT 之商。F4 在满足条件时再比较保留实际驱动与退回源波两种候选。以下判据仅用于无噪声仿真初筛。

- `FINISHED` 表示采集流程结束。`CONTROLS_OK` 仅表示 ACT 跨组对照条件通过。逐点看 `FIT` 和 `DEVIATION`，两者限当前候选模型。复数偏差门限 0.001，F0 映射门限 0.02。
- `TERM8_OBS_ONLY` 只记录观测，不套用 TERM10 公式。`MIXED_OR_INVALID` 或 `INCONCLUSIVE` 表示状态、数据或对照不满足要求，不能归因于真差分算法。`TERM10_REJECTED` 表示重设命令被拒绝。
- `F0_MAPPING` 表示基础激励或输出映射不符。`S_CONTROL` 表示修正后 S 参数不符合目标。`REPEAT` 表示 ACT 两轮修正或原始比值不可复现。`RAW_CHANGED_OR_MISSING` 表示原始相对幅相或单路幅度变化超限，或缺少可比原始数据。`DISPLAY_MISMATCH` 表示屏幕方程与接收机复算不一致。
- 若运行中断，已写入的扫描仍会保留。`INCOMPLETE` 仅供排障。结果默认保存在本机，不自动上传。

```powershell
uv run experiments/true_mode/auto_verify.py --plan
uv run experiments/true_mode/auto_verify.py --replay "experiments/true_mode/runs/本次目录名"
uv run python -m unittest discover -s experiments/true_mode
```

回放会重新生成报告和两份 CSV，保留采集时的原始事件及压缩包。离线测试使用合成应答，不代表目标固件已验证。


## 交互观察 · 只切换激励

在 Windows 启动四端口 N5247B Simulator，使用一个全新的标准 CH1（默认窗口只有 S11、修正关闭、内部触发）。保留现有工作前请先存档。需要 Keysight IO Libraries 和 uv。进入仓库根目录运行以下命令，无需手动建立校准集、导入文件或创建迹线。

```powershell
uv run experiments/true_mode/setup_traces.py --sim
```

[脚本](experiments/true_mode/setup_traces.py) 默认使用本机 `TCPIP0::127.0.0.1::hislip0::INSTR`。若本机模拟器使用其他 HiSLIP 编号，可追加 `--visa "TCPIP0::127.0.0.1::hislip1::INSTR"`。将仓库放在英文路径下。脚本使用同目录的 [五点 S4P](experiments/true_mode/true_mode_raw.s4p)，新建一个唯一命名的 Full 4P+，写入并回读下文的九项误差系数。所有比较都使用这一份 CalSet。

1. 启动后已处于**单端、ACT、连续扫描**。看窗口 4 的 M1（1.25 GHz），记录 `Re_D1_over_B1`。
2. 在终端输入 **`t` 并回车**，程序开启 True Mode，同时保留差模与共模测量，设置两个平衡端口各约 −6.99 dBm。观察同一 Marker 的符号和窗口 2 的两条曲线。首次 iTMSA 若提示 IFMUX Cal，按提示完成并重启应用，再在全新 CH1 运行。
3. 输入 **`s` 并回车**，返回单端 −10 dBm。确认读数恢复。无需重跑脚本。也可以在 **Meas → Balanced → Topology** 保持 BAL-BAL 和原配对，手动切换两个平衡端口的 True Mode。手动切换时检查每臂功率，并在终端直接按回车刷新读数。
4. 需要观察修正时，输入 `a`、`m`、`r` 各自切换 ACT、MATC、RESP。输入 `q` 退出程序，模拟器保留当前配置和连续扫描。脚本不执行 Preset，会修改 CH1、全局 Dummy DUT 和 Noise，结束后不会自动恢复。

### 只看这几条迹线

下表为 **ACT、1.25 GHz** 的理想预测。B 和 D 是物理端口 2、4 的接收机，后缀 1、3 是 Source Port 选择号。Tr 编号由仪器分配，终端打印本次对应关系。

| 窗口 | 迹线 | 单端 | True Mode | 观察重点 |
|---|---|---:|---:|---|
| 4 | Re_D1_over_B1 | +0.2000 | −1.3333 | 首选。正值变负值，两路输出从同相变为反相 |
| 4 | Re_B3_over_D3 | +0.4000 | +1.1667 | 共模对照。这里特意取 B3/D3，避开 1 GHz 的零分母 |
| 2 | B_src1、D_src1 | D 比 B 低 13.98 dB | D 比 B 高 2.50 dB | 两条线的上下顺序互换 |
| 3 | B_src3、D_src3 | B 比 D 低 7.96 dB | B 比 D 高 1.34 dB | 从仅端口 3 激励切到共模 |
| 1 | SDD21、SCC21 | −10.03、−4.66 dB | 预计基本不变 | 线性网络对照，不能靠这两条判断双源是否生效 |

窗口 4 用 Equation Editor 对窗口 2、3 的复数迹线做除法，再显示实部。脚本用同一次暂停扫描的 SDATA 独立复算。若方程不可用或显示与复算不一致，直接看窗口 2 及终端的 D1/B1。若 1 GHz 自检提示失败，先排查双源激励与接收机映射。

**区分激励变化与修正变化**可再做两次按键对照。先 `s → a → m`，再 `t → a → m`。看窗口 4 第一条曲线 M2（1.50 GHz），单端预期 +0.18 → +0.20，真差模预期 −1.20 → −1.3333。两组修正比均为 1/0.9 时，输出虽有变化，本例的负载修正量相同。切 `a → r` 时看 M3（1.75 GHz），预测该比值的幅度加倍。以下手动步骤供排障或独立复核。

不带 `--sim` 只打印预览。离线运行 `uv run python experiments/true_mode/test_setup_traces.py` 可用模拟应答检查配置和切换流程，不代表已在 Keysight 固件上运行。出现错误时查看脚本目录的 `panel_*.log`，该日志仅供本地调试。相关接口见 Keysight [平衡测量示例](https://helpfiles.keysight.com/csg/NA520xA/Programming/GPIB_Example_Programs/Create_a_Balanced_Measurement_using_SCPI.htm)、[平衡端口开关](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Calculate/FSimulatorBalun.htm)和[迹线方程](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Calculate/Equation.htm)。

## 1. 测什么

固定 BAL1 = (1+, 3−)，BAL2 = (2+, 4−)。B 对应物理端口 2，D 对应物理端口 4。对每一种修正模式，取同一激励、同一次完整扫描中两条**非比值**迹线 B、D 的复数修正值，计算 $Q=b_4/b_2=D/B$。保留符号和相位。

| 记录名 | 扫描方式 | 激励 | 用途 |
|---|---|---|---|
| SE1 | 标准单端 | 仅物理端口 1 | 识别第一条输入路径 |
| SE3 | 标准单端 | 仅物理端口 3 | 识别第二条输入路径 |
| DM | iTMSA 正向差模 | 1、3 同时激励，目标等幅反相 | 观察相减及失配修正 |
| CM | iTMSA 正向共模 | 1、3 同时激励，目标等幅同相 | 检查相位反转与相加 |
| SE1′、SE3′ | 回到标准单端 | 依次激励 1、3 | 排查通道状态变化和漂移 |

另加一组 **MM** 对照，用相同的端口配对、单端逐个激励计算 Sdd21 和 Scc21。这里 MM 是本实验的记录名，混合模式的界面拓扑选 **BAL-BAL**。这一步可以区分混合模式数学转换与真实双源激励。线性 DUT 的两种测法应给出相近的校正后混合模式 S 参数，即使各接收机的波量不同。

## 2. 只设置一次的实验条件

### 2.1 检查环境

1. 保存原状态，另开独立的四端口 Simulator 会话。确认支持第二源和 iTMSA（S9x460A/B）。先试建真差分测量。首次使用若触发 IFMUX Cal，按界面提示完成并重启应用，再开始正式设置。
2. 在全新、未校准的标准 CH1 上选 LIN、1–2 GHz、**5 点**、IFBW 1 kHz、各端口 50 Ω、Power Waves。设 Hold，关闭平均、平滑、端口延伸、额外夹具网络、阻抗转换和接收机调平。保留混合模式测量需要的拓扑功能。关闭端口子集修正。
3. 标准单源设 −10 dBm。真差分和真共模的逻辑输入功率设约 −7 dBm，确认界面显示每臂约 −10 dBm。功率和相位附加偏置均为 0，记录实际衰减档位。此处控制每臂功率，双源总功率比单源高约 3.01 dB。
4. 下载 [true_mode_raw.s4p](experiments/true_mode/true_mode_raw.s4p) 的原始文件。在 **Utility → Macro → Dummy DUT Tool → Load** 中选该文件，Noise 置 OFF。五个频点代表五个独立网络状态，保持频率网格不变。
5. 建立并选中 S11。下文 SCPI 仅用于在 Keysight Connection Expert 的 Interactive IO 中**手动逐条**构造仿真误差项和核对状态。先查询 `*IDN?`、`SYST:SIM:DUT:NOIS:STAT?`、`SENS1:CORR:STAT?`、`SYST:ERR?`，确认型号与固件、仿真噪声 0、修正 0、错误码 0。禁止向实机或已有工作校准集写入下列人工系数。

### 2.2 创建独立的 Full 4P+ 校准集

将 `TMNEW01` 换成未占用的纯字母数字名称。每条查询都要读完返回值，每条写入后检查 `SYST:ERR?`。以下是按 PW05 接口扩展的四端口配置，需在目标固件核实。

```text
FORM:DATA ASC
SENS1:CORR:MOD TERM10
SENS1:CORR:CSET:CRE:DEF 'TMNEW01','Full 4P+(1,2,3,4)'
SENS1:CORR:CSET:NAME?
SENS1:CORR:STAT ON
SENS1:CORR:CSET:ETER:CAT?
```

确认活动名称是刚创建的新集，目录包含四端口匹配、跟踪和功率响应项。若创建失败、名称不符或缺项，停止写入。每次写入前用 `SENS1:CORR:CSET:NAME?` 再确认。每行五对实部、虚部按频率升序排列。

```text
SENS1:CORR:CSET:ETERM "SourceMatch(2,2)",0,0,0,0,0.25,0,0,0,0,0
SENS1:CORR:CSET:ETERM "LoadMatch(2,1)",0,0,0,0,0.25,0,0,0,0,0
SENS1:CORR:CSET:ETERM "LoadMatch(2,3)",0,0,0,0,0.25,0,0,0,0,0
SENS1:CORR:CSET:ETERM "LoadMatch(2,4)",0,0,0,0,0.25,0,0,0,0,0
SENS1:CORR:CSET:ETERM "ResponseTracking(b2)",1,0,1,0,1,0,2,0,1,0
SENS1:CORR:CSET:ETERM "SourceMatch(1,1)",0,0,0,0,0,0,0,0,0.2,0
SENS1:CORR:CSET:ETERM "LoadMatch(1,2)",0,0,0,0,0,0,0,0,0.2,0
SENS1:CORR:CSET:ETERM "LoadMatch(1,3)",0,0,0,0,0,0,0,0,0.2,0
SENS1:CORR:CSET:ETERM "LoadMatch(1,4)",0,0,0,0,0,0,0,0,0.2,0
SENS1:CORR:CSET:SAVE
SENS1:CORR:STAT OFF
SENS1:CORR:STAT ON
*OPC?
SENS1:CORR:CSET:NAME?
SENS1:CORR:STAT?
SENS1:CORR:MOD?
SYST:ERR?
```

逐项用 `SENS1:CORR:CSET:ETERM? "LoadMatch(2,1)"` 这样的查询回读上面 9 行，保存结果。复数绝对偏差应小于 $10^{-6}$。其余误差项沿用理想值，方向性和串扰为 0，反射、传输及其余接收机跟踪为 1。**从这里开始冻结 CalSet**，切换激励、修正模式和频点均无需再写系数。

| 点 | GHz | 校正后网络特征 | 目的 |
|---|---:|---|---|
| F0 | 1.00 | 两条独立通路，S21 = S43 = 0.45 | 检查端口映射与双源相位 |
| F1 | 1.25 | 增加 S23 = 0.18、S41 = 0.09，S22 = 0.4 | 无仪器失配的相干叠加基线 |
| F2 | 1.50 | 目标 S 同 F1，端口 2 匹配项为 0.25 | 检查 ACT 到 MATC 的负载修正 |
| F3 | 1.75 | 原始矩阵同 F1，只把 b2 响应跟踪改为 2 | 分离 RESP 和 ACT |
| F4 | 2.00 | 传输同 F1，S11 = 0.5，S22 = 0，端口 1 匹配项为 0.2 | 分辨保留实际入射波与退回源波 |

所有网络互易，未列的耦合与反射为零。同一物理端口的源匹配和各方向负载匹配在本实验中故意设成相同值，便于生成自洽的原始矩阵。此设计无法识别固件具体选用了哪一个同值的误差项。

## 3. 手动采集顺序

### A. 标准单端基线

1. True Mode 关闭。建立 S21、S23、S41、S43、S11、S22。先检查 F2 的 S21 和 S23 从原始 0.50、0.20 修正到 0.45、0.18，S22 从 0.444444 修正到 0.4。F4 的 S11 从 0.555556 修正到 0.5。若不符，先排查文件、端口顺序、频率点和误差项回读。
2. **Meas → Receivers**，选择非比值测量，分母选 1。建立 B、D 各两条，Source Port 分别选物理 1 和 3。建议按 `B_SE1`、`D_SE1`、`B_SE3`、`D_SE3` 标记。可另加 R1（源 1）、R3（源 3）及 A、C 供诊断。
3. 按下方“每组如何读数”完成四轮记录。SE1 和 SE3 可以在同一次完整通道扫描中采集，分别计算各自的 Q。不要直接拿不同激励状态的复数波相减。

### B. 只改变数学表示

在 **Meas → Balanced → Topology** 选择 BAL-BAL，指定 (1,3)、(2,4)，保持 Single-Ended Stimulus。建立 Sdd21 和 Scc21，选 ACT 完整单扫，记录复数值。用 A 组修正后的单端 S 参数独立核对：

$$
S_{dd21}=(S_{21}-S_{23}-S_{41}+S_{43})/2
$$

$$
S_{cc21}=(S_{21}+S_{23}+S_{41}+S_{43})/2
$$

F0 两者均为 0.45，F1～F4 分别为 0.315 和 0.585。先确认这一关，避免把端口极性接反当成双源误差。

### C. 开启真差分和真共模

1. 在相同 BAL-BAL 拓扑下将 Stimulus 改为 True Mode，保留差模与共模扫描。检查逻辑功率、每臂功率和偏置。重新核对 CalSet、Correction ON、TERM10。若切换导致修正失效，尝试重新应用原集并回读 9 项，无法恢复时记录为条件不满足。
2. 在 **Meas → Receivers** 重新确认每条迹线的激励定义。iTMSA 下非比值接收机的 **Source Port 1** 表示 BAL1 差模，**Source Port 3** 表示 BAL1 共模。分别建立 `B_DM`、`D_DM`、`B_CM`、`D_CM`，分母为 1。此处的 3 已不表示仅物理端口 3 发射。
3. 可加比值迹线 R3/R1，按激励状态观察两源的幅相变化。Keysight 提醒 iTMSA 下单独的非比值参考接收机读数可能不准确。R3/R1 仅作辅助观察，不直接代替校正后的 $a_3/a_1$。保留 Sdd21、Scc21 与 B 组对照。
4. 按下方方法记录四轮。先看 F0 的 ACT，DM 应有两路等幅反相输出，CM 应有两路等幅同相输出。若切换只改变标签、始终只有一路输出或 DM 与 CM 完全相同，先检查拓扑、Source Port、选件及扫描完成状态。仍不通过时，记为**未证实双源激励**，不继续推断双源算法。

### D. 返回标准单端

关闭 True Mode，恢复 A 组的激励选择和每端口功率。复核 CalSet 名称、九项回读和修正状态，按 A 组再测一遍。若前后无法复现，保留两组结果并先排查状态变化。结束后恢复原 Dummy DUT、Noise 和应用状态。

### 每组如何读数

在 **Cal → Main → Correction Methods → Power Wave Correction Type** 按 **RESP → ACT → MATC → ACT 复测** 切换。每次切换单独触发完整 Single，等所有必要的预扫和测量结束、迹线更新后在 Hold 下同时记录 B、D。切勿每读一条迹线就重新触发。可在界面读取五个 Marker 的实部、虚部，或用下列手动查询减少抄录。每条查询均需读取返回值。

```text
SENS1:CORR:CSET:NAME?
SENS1:CORR:STAT?
SENS1:CORR:MOD?
SENS1:CORR:WAVE?
SENS1:SWE:MODE SING
*OPC?
CALC1:PAR:CAT:EXT?
SYST:ERR?
```

从目录中找到实际测量名，替换下例的 `MEASNAME`。若用界面触发，省略上面的 SING。每条 B、D 分别读以下内容，切换迹线时保持暂停。

```text
CALC1:PAR:SEL 'MEASNAME'
CALC1:DATA? SDATA
CALC1:DATA? RDATA
SYST:ERR?
```

- 用两条非比值迹线各自的 SDATA 算 Q。RDATA 留作判断原始激励是否改变。直接建立的比值迹线可能经过不同修正，不用于替代这一步。
- 若只读到对数幅度和角度，则 $Q=10^{(L_D-L_B)/20}\exp[j(\phi_D-\phi_B)\pi/180]$，角度以度为单位。跨扫比较幅度或同次扫描内形成的复比值，避免使用绝对相位差。
- 每轮都核对波修正模式的回读。若固件拒绝切换、强制改变误差模型或不提供对应迹线，将该项记录为 `UNAVAILABLE`。即使菜单可切换，也要用 F2、F3 检查它对读数是否有作用。
- 若某模式的原始 D/B 或单路原始幅度发生超出重复性的变化，标明激励或数据路径也可能变化，避免把所有差值归因于后处理。

## 4. 预测值和判读方法

下表是**待检验的模型**。假设 DM、CM 在 DUT 面等幅，端口间相位分别为 180°、0°。ACT 包含负载再反射，MATC 保留两个实际激励分量并去除负载返回波，RESP 各自除以接收机响应跟踪。Q 是复数，负号表示 180°。

| 点 | 修正模式 | SE1 | SE3 | DM | CM |
|---|---|---:|---:|---:|---:|
| F0 | 全部 | 0 | 分母为零 | −1 | +1 |
| F1 | 全部 | 0.20000 | 2.50000 | −1.33333 | 0.85714 |
| F2 | RESP、ACT | 0.18000 | 2.25000 | −1.20000 | 0.77143 |
| F2 | MATC | 0.20000 | 2.50000 | −1.33333 | 0.85714 |
| F3 | RESP | 0.40000 | 5.00000 | −2.66667 | 1.71429 |
| F3 | ACT、MATC | 0.20000 | 2.50000 | −1.33333 | 0.85714 |
| F4 | ACT、MATC，实际入射波保持不变 | 0.20000 | 2.50000 | −1.33333 | 0.85714 |

### F0、F1 · 双源是否共同参与测量

F0 的 SE3 用 B/D 接近 0 判断。F1 在 $a_1=1$ 的归一化下，DM 的 $(b_2,b_4)=(0.27,-0.36)$，CM 为 $(0.63,0.54)$。若 DM、CM 都落在 SE1 的 0.2 或 SE3 的 2.5 附近，检查是否实际采到单源数据。比值与双源预测一致仅表明外部响应符合相干叠加，无法从仿真输出证明硬件时序。

### F2 · 负载失配是否按相同规律被消除

此点 $a_2=0.25b_2$，$S_{22}=0.4$，$S_{42}=0$。以 DM 为例：

$$
b_2^{ACT}=(0.45-0.18)/(1-0.25\times0.4)=0.30,\qquad b_2^{MATC}=0.27
$$

$b_4$ 保持 −0.36。只要该激励的两源相对幅相在模式切换时稳定，四种激励都应满足：

$$
K_L=Q_{MATC}/Q_{ACT}=1/0.9,\qquad 20\log_{10}|K_L|=+0.91515\ \mathrm{dB}
$$

**先比较修正量，再比较绝对 Q。** 若单源和双源的 $K_L$ 都符合，说明在该网络上观察到相同的负载修正规律。若单源符合而双源接近 1，说明双源迹线上未观察到预期变化，仍需排查 WAVE 是否作用于该迹线。

### F3 · 接收机响应修正是否独立

b2 的响应跟踪为 2。若 RESP 将 B 除以 2，D 不变且 ACT 沿用单源模型，则 $K_R=Q_{RESP}/Q_{ACT}=2$，即 +6.02060 dB。若测得 0.5，检查是否采用乘法或比值方向颠倒。若为 1，先检查响应项回读、激励和迹线类型。比较同一频点的四种激励，F1 用于辅助核对。

### F4 · 保留实际入射波，还是退回源激励分量

此点没有输出负载返回波。令 $\rho=a_3/a_1$，则模型给出：

$$
Q(\rho)=\frac{0.09+0.45\rho}{0.45+0.18\rho},\qquad
\hat\rho=\frac{0.45Q_{ACT}-0.09}{0.45-0.18Q_{ACT}}
$$

端口 1 的独立源波 $g_1=a_1-0.2b_1=0.9a_1$，$g_3=a_3$。在原始激励稳定、ACT 输出模型成立的条件下，用同一轮 ACT 反推的 $\hat\rho$ 计算两个 MATC 候选。

| 候选 | MATC 预测 | ACT 已达到理想差模时 |
|---|---|---:|
| 保留两路实际入射波 | $Q(\hat\rho)$ | −1.33333 |
| 两路均退回独立源波 | $Q(\hat\rho/0.9)$ | −1.64000 |

不要强行假设双源已调到理想状态。例如两路独立源等幅反相且没有预补偿时，$\rho=-0.9$，ACT 的 Q 将接近 −1.09375。若两种候选均不符，保留原始数据。Q 对两臂同时乘相同复系数不敏感，无法证明绝对功率归一化方式。

## 5. 如何报告结果

以下为无噪声模拟器首轮的建议判据，使用导出的复数数据。手抄时应把显示舍入误差计入容差。

1. 先验检查修正状态和 F0 双源响应，再核对 A、B 的 S 参数，复数绝对误差建议不超过 $10^{-4}$。单源基线失败时不评价双源修正。
2. 分母幅度低于两路较大幅度的 $10^{-4}$ 时不算 Q，两路都近零时判无效。取同一状态下两轮 ACT 的 $|Q_{ACT2}-Q_{ACT}|$ 以及单源返回复测差值，若超过 0.001，先解决重复性问题。
3. 对每个候选计算 $|Q_{obs}-Q_{pred}|$，初筛容差为 0.001。对 $K_L$、$K_R$ 的幅度差初筛用 0.02 dB，并检查相位差接近 0°（建议 ±0.2°）。重复性差、分母过小、候选无法分开或原始激励明显改变时，结论为不确定。
4. 分别写出 SE1、SE3、DM、CM 的修正量与残差。若只有绝对 Q 不同，修正量一致，只能说明激励响应不同。若单源通过、双源稳定偏离且各项控制通过，可报告该固件和迹线的可观测修正差异。即便全部通过，也不能据此断言固件内部采用相同的误差矩阵。

每轮新建 `experiments/true_mode/results/runNN/`，记录环境、端口映射、实际功率与衰减、CalSet 名称及回读、波模式、异常和界面截图。模拟器与实机分开归档，公开前去除序列号、本机路径及凭据。建议每个频点、激励、修正模式一行，ACT 复测用 ACT2 标识。

```csv
run,stage,stimulus,wave,Hz,B_re,B_im,D_re,D_im,Braw_re,Braw_im,Draw_re,Draw_im,Q_re,Q_im,Sdd21_re,Sdd21_im,Scc21_re,Scc21_im,status,note
```

### 可选的离线复核

在仓库根目录运行下列命令。它仅检查合成输入并打印候选值，不连接 VNA。文件中原始矩阵 $M$ 与目标矩阵 $S$ 满足 $M=S(I+\Gamma M)$，$\Gamma$ 为各端口匹配项组成的对角阵。通过该检查不代表 Simulator 支持 iTMSA 的全部接收机功能。

```bash
uv run --with numpy python experiments/true_mode/check_input.py
```

### 资料

- [Keysight iTMSA](https://helpfiles.keysight.com/csg/NA520xA/Applications/iTMSA.htm) 给出 IFMUX、端口配对、逻辑功率、接收机 Source Port 和参考接收机限制。
- [Keysight TMSA 技术说明](https://www.keysight.com/it/en/assets/7018-01534/technical-overviews/5989-6421.pdf) 说明双源校正与四端口误差矩阵的关系。该说明未公开本实验的 WAVE 候选公式。
- [Simulator](https://helpfiles.keysight.com/csg/NA520xA/S0_Start/Simulator.htm)、[CalSet 命令](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Sense/CorrCset.htm) 和 [Correction 命令](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Sense/Sense_Correction.htm) 说明 Dummy DUT、校准集与波修正设置。
- [PW05 单源基线](experiments/PW05/README.md) 给出本仓库单源模型和既有实验范围。
