# PowerWave

使用 Keysight PNA-X Simulator 验证功率波修正算法。仓库保存实验代码、Touchstone 输入、校准集设置、模拟器数据和离线复算结果。

| 实验 | 条件 | 数据与结果 |
| --- | --- | --- |
| PW01 v2 · RESP、ACT 和 MATC | N5247B · A.20.95.05 · TERM10 · 单位跟踪 | [测量数据](PW01_A209505/) · [11 点复算结果](PW01_A209505/comparison_v2.csv) · [理论预测](predictions.csv) |
| [PW02 · 接收机响应跟踪](experiments/PW02_04/) | 逐个改变 a1、b1、a2、b2 的 ResponseTracking | [采集摘要](experiments/PW02_04/results/run01/summary.csv) · [结论](experiments/PW02_04/results/run01/) |
| [PW03 · 反射跟踪](experiments/PW02_04/) | 单独改变 ReflectionTracking(1,1) | [与 PW02 联合采集](experiments/PW02_04/results/run01/) |
| [PW04 · 传输跟踪](experiments/PW02_04/) | 单独改变 TransmissionTracking(2,1) | [与 PW02 联合采集](experiments/PW02_04/results/run01/) |
| [PW05 · 联合复数误差项](experiments/PW05/) | TERM10 · 11 轮 · 44 次单扫 | [采集报告](experiments/PW05/results/run01/report.txt) · [11/11 通过，仅 PRODUCT 符合](experiments/PW05/results/run01/) |
| [PW06 · 8 项与 10 项双向转换](experiments/PW06/) | 独立 SOLT、双向四波、TERM10 与 TERM8 切换 | [离线报告](experiments/PW06/offline_report.txt) · [首轮模拟器报告](experiments/PW06/results/run01/) · 重建 11/11，跨模型待确认 |
| [PW07 · 参考接收机功率和相位](experiments/PW07/) | P1、P2 解耦，8 组功率、16 次单扫、704 个参考波样本 | [自动采集与回放](experiments/PW07/run.py) · 模拟器待采集 |
| [真差分与标准 S 参数自动验证](true_mode_readme.md) | 同一四端口 CalSet · 逐扫回读误差模型 · 单源、差模、共模 | [五点仿真输入](experiments/true_mode/true_mode_raw.s4p) · [A.20.95.05 首轮报告](experiments/true_mode/results/A209505_TMC85DB81830/report.txt) · 真差分对照未通过 |

## 真差分对照

在全新四端口 N5247B Simulator 默认 CH1（仅 S11、未校准）运行 [auto_verify.py](experiments/true_mode/auto_verify.py)。脚本全自动切换激励和波修正，记录 TERM10 / TERM8 的状态变化。查看运行目录下的 report.txt。详见[自动验证、回放与交互观察](true_mode_readme.md)。

```powershell
uv run experiments/true_mode/auto_verify.py --sim
```

## PW05 联合验证

在 N5247B Simulator 的全新未校准 CH1 运行，确认 HiSLIP 指向本机模拟器。[运行说明与公式](experiments/PW05/README.md)包括离线回放方法。结果先看本次采集目录内的 report.txt。

```powershell
uv run python experiments/PW05/test_pw05.py
uv run --with pyvisa python experiments/PW05/run.py --sim
```

## PW02–PW04 联合采集

在安装了 Keysight IO Libraries 的 Windows 电脑上启动 N5247B Simulator，准备未校准的标准 CH1，先确认本机 HiSLIP 地址指向模拟器。详见[设置和结果判读](experiments/PW02_04/README.md)。

```powershell
uv run python experiments/PW02_04/test_tracking.py
uv run --with pyvisa python experiments/PW02_04/run.py --sim
```

## PW01 快速开始

安装 Python 3.10+ 和 uv 后，在终端运行以下命令。离线测试包含故意引入的异常数据，正常结束时会打印 `Offline checks passed`。

```powershell
git clone https://github.com/fishbupt/PowerWave.git
cd PowerWave
uv run python test_offline.py
uv run python power_wave.py --replay PW01_A209505
```

## PW01 v2 · N5247B Simulator 功率波修正验证

### 本次结论

在 A.20.95.05、标准通道、TERM10、端口 1 单源、人工单位跟踪的测试中，保持实际入射波 a1 的 MATC 模型符合全部 11 个频点。旧模型保持初始源波不变，只符合其中 4 点。本版使用相同的 S2P 和校准参数，保留旧模型预测作为对照。依据同一组数据修订并回放，结果属于样本内检验。

## 离线复算

PW01_A209505 下的 5 份输入 CSV 由本次提供的 SCPI 日志中的 SDATA 复数回读整理而成，频率由扫频设置还原。回放无需连接仪器或安装 PyVISA。在仓库根目录执行以下命令。

```powershell
uv run python power_wave.py --replay PW01_A209505
```

也可以把最后一个参数换成原来的结果文件夹。程序读取 unity、RESP、ACT、MATC、ACT2 五份 CSV，在同一目录写入或更新 comparison_v2.csv，保留原 comparison.csv。若比较不同扫描，使用各自的 a1 消除共同相位偏移，再单独对比 a1 幅度。若需独立确认，可换用新的复数 DUT 或不同激励端口，届时需一起调整模型与判据。

## 可选的模拟器重新采集

1. 在 Windows 本机启动一份独立的 N5247B Simulator，选择 2 或 4 端口。需要带远程控制的 Standard 或 Advanced Simulator、Keysight IO Libraries、Python 3.10+ 和 uv。请确认 VISA 地址指向本机模拟器，勿连接真实仪器。
2. 使用全新的普通 S 参数通道 CH1，保留默认内部触发，关闭校准、平均、夹具仿真、端口延伸、平滑及接收机调平。脚本会设置 CH1，创建 8 条隐藏测量和一个唯一命名的 PW 校准集，改变全局 Dummy DUT 和噪声设置，最终停在 ACT 和 Hold。它不执行 Preset，不删除已有校准集，也不自动恢复设置。需要保留当前状态时请先保存。建议将仓库放在本机英文路径下，在仓库根目录运行。

```powershell
uv run python power_wave.py
uv run --with pyvisa python power_wave.py --sim --visa "TCPIP0::127.0.0.1::hislip0::INSTR"
```

第一行只打印预测值，第二行才连接模拟器。结果在当前目录的时间戳子目录中。程序检查型号、模拟器专用查询、校准集名、误差项回读和 SCPI 错误。连接失败时先用 Connection Expert 确认本地地址。本组数据由 A.20.95.05 模拟器采集，v2 的判据调整已通过离线复算。如某条命令被拒绝，请从 io.txt 定位首个错误，用下述手动流程核查。不要对别的校准集执行写操作。

## 手动流程

1. 在 CH1 配置 LIN、1–2 GHz、11 点、−10 dBm、50 Ω。Utility → Macro → Dummy DUT Tool，载入 dummy_raw.s2p 并关闭 Noise。target_corrected.s2p 仅用于对照。11 个频点代表不同网络状态，切勿插值。
2. 建立 S11、S21、S12、S22，以及以端口 1 为激励的非比值接收机 a1、b1、a2、b2。可用 CALC1:PAR:DEF:EXT 'PA1','a1,1' 等命令。物理名称依次为 R1、A、R2、B。功率波采用实数 50 Ω 参考。
3. 用 Connection Expert 逐条执行 setup_scpi.txt，先将 PWREPLACE 改为一个未使用的纯字母数字名称。先执行至 NAME?，仅当回读确认为新建校准集时才继续。此时先采集单位校准基线，选 RESP 并单扫。核对四个 S 参数是否等于 dummy_raw.s2p，且 b1/a1、b2/a1 等于其 S11、S21。若不成立，先排查端口映射、噪声与模拟器对非比值波的支持。
4. 执行余下的误差项写入、保存和重启修正命令。各点源匹配和负载匹配在端口 1 均为 0.2，端口 2 均为 0.25，方向性 EDIR(1,1) 为 0.05，其余沿用单位校准。选 TERM10，等价于忽略串扰的 12 项模型。检查 ETERM 目录、校准类型 Full 2P+ 和修正状态。如需检查数值可用 SENS1:CORR:CSET:DATA? ELDM,2,1 等。未验证时请勿改用 TERM8，本用例没有构造独立的原始 R2 数据。
5. Cal → Main → Correction Methods → Power Wave Correction Type，按 RESP、ACT、MATC、ACT 再测顺序，每次切换后均触发完整单扫并等待结束。SCPI 例子如下，每条查询都要读取返回值。PA1 换成对应测量名。对每条迹线在同一扫描暂停时读取，不要逐条重扫。

```text
SENS1:CORR:WAVE ACT
SENS1:CORR:WAVE?
SENS1:SWE:MODE SING
*OPC?
CALC1:PAR:SEL 'PA1'
CALC1:DATA? SDATA
CALC1:DATA? RDATA
SYST:ERR?
```

6. 确认三种模式下修正后的四个 S 参数均等于 target_corrected.s2p。计算同一模式同一次扫描内的复比值，跨模式只比较幅度。不要把 RDATA 当成已校准波。结束后可在 Cal Set Manager 中按本次运行的 PW 名称识别测试集，按需清理，并手动恢复 Dummy DUT 与 Noise。

## 如何构造测试数据

以 s=0.2、l=0.25、d=0.05 表示源匹配、负载匹配、方向性。假定正反向单位跟踪，端口 2 方向性为 0。令 G=diag(s,l)，D=(1−s S11)(1−l S22)−s l S12 S21。构造的两端口原始矩阵为 M=diag(d,0)+S(I−GS)⁻¹。S2P 文件采用 RI 格式，顺序是 S11、S21、S12、S22。该矩阵模拟单位源波下的两次独立激励，并非直接指定真实端口阻抗。

令端口 1 的归一化激励为 1，端口 2 无独立激励。以下均为待检验假设。

- RESP 在单位响应跟踪下应得到 b1/a1=M11、b2/a1=M21。控制点 1 GHz 的 b1/a1 应为 0.05，即 −26.02 dB。ACT、MATC 应接近零，零值按复数绝对误差判断。该测试不验证非单位响应系数是乘还是除。
- ACT 的 a1=(1−l S22)/D，b2=S21/D，b1/a1=S11+S12 l S21/(1−l S22)，b2/a1=S21/(1−l S22)。验证 a2/b2=l。在本例中，初始源波的幅度可由 RESP 的 a1 取得。ACT 相对 RESP 的 a1 差值为 20 log10|(1−l S22)/D|。
- MATC 保持 a1=ACT 的 a1，置 a2=0。此时 b1=S11 a1，b2=S21 a1。等价地，b1 与 b2 分别减去 S12 a2 和 S22 a2，其中右侧的波均为 ACT 值。ACT 减 MATC 的 a1 差值为 0 dB，b2 差值为 −20 log10|1−l S22|。
- 1.7 与 1.8 GHz 只有 S12 的符号改变。交叉项引起的 a1 变化同时出现在 ACT 和 MATC 中，因此计算两种模式的差值时抵消。可以观察到 b1/a1 在 ACT 模式下分别为 +0.0625 和 −0.0625，MATC 下均接近 0。旧版预测的 +0.10926 和 −0.10790 dB 实际对应这两个频点的 ACT 与 RESP 的 a1 幅度差。

## 结论边界与结果文件

- predictions.csv 为理论值。comparison_v2.csv 含逐点幅度差、复数比值误差、返回波贡献扣除残差和旧版预测（old_ 前缀）。unity、RESP、ACT、MATC、ACT2 的 CSV 保存 SDATA，在线采集时带 _raw 后缀的文件保存 RDATA。io.txt 是命令和回读记录。
- CHECK 表示单位校准输入、接收机映射、修正后的 S 参数或重复性检查未通过，不能用该点下算法结论。若全部模式完全相同，检查误差项、模式回读以及非比值波是否参与仿真。先看原始数据在每种模式下是否可重复。
- CONSISTENT 表示复比值误差和 S 参数绝对误差不超过 1e−4，且功率差残差及 ACT 重复差不超过 0.01 dB。DEVIATION 表示前置检查通过但至少一个待检验关系不满足。阈值是本用例建议值，并非厂家指标。若只有某一类比值失败，应分别看各列。实测过程中若原始波幅值变化，需先排查激励是否一致。
- 只能检验该版本在相应输入下的数学等价性，无法确定内部代码路径、绝对 dBm 准确度、真实功率传感器失配补偿或完整 8 项误差模型。
- 可执行 uv run python test_offline.py 复核矩阵反演、不同扫描间相位偏移下的判据和异常样本及固定源波假设的反例。该脚本不会连接模拟器。执行 python power_wave.py --generate 可在当前目录重新生成两个 s2p、预测表与命令清单。

## Keysight 帮助

- [Simulator / Dummy DUT](https://helpfiles.keysight.com/csg/NA520xA/S0_Start/Simulator.htm)
- [Cal Set 创建和误差项](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Sense/CorrCset.htm)
- [功率波及误差模型切换](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Sense/Sense_Correction.htm)
- [功率波定义](https://helpfiles.keysight.com/csg/NA520xA/S3_Cals/Guided_Power_Calibration.htm)
