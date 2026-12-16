# PW05 · TERM10 复数误差项联合验证

PW02–PW04 已经分别改变单个跟踪项。PW05 检验多个跟踪项同时非单位、方向性和端口匹配同时非零时，是否仍能从原始复数测量值和校准集回读值复现四个功率波。**[首轮模拟器采集](results/run01/)的 11 轮均通过，7 个 ACT 候选中仅 PRODUCT 符合。** 在仓库根目录执行 `uv run python experiments/PW05/check_report.py` 可核对报告并比较理论模型差异。

## 在仓库根目录运行

需要 Python 3.10+ 和 uv。在线采集使用装有 PyVISA 后端（如 Keysight IO Libraries Suite）的 Windows 主机。启动 N5247B Simulator，准备一份全新的标准 CH1，关闭校准、夹具仿真、端口延伸、接收机调平及平滑，保留默认内部触发。确认本机 HiSLIP 地址指向模拟器。目标固件为 A.20.95.05，实际版本以 run.json 为准。

```powershell
git pull --ff-only
uv run python experiments/PW05/run.py --plan
uv run python experiments/PW05/test_pw05.py
uv run --with pyvisa python experiments/PW05/run.py --sim
```

前两条 Python 命令均为离线操作。最后一条使用 `TCPIP0::127.0.0.1::hislip0::INSTR`，可追加 `--visa "本机模拟器地址"`。保留整个仓库的目录结构，采集依赖 PW02_04 中已验证过的 SCPI 接口。

程序在写入前检查机型、模拟器查询及校准开关。脚本会改变 CH1 和全局 Dummy DUT，关闭模拟噪声，新建八个测量和独立命名的 Full 2P+ 校准集。每次修改前检查校准集名称。正常结束时误差项回到单位校准，通道停在 ACT、Hold。原有的显示、通道和全局配置不会自动恢复。异常中断时保留已采集的数据和当前设置，另开新会话重采可避免覆盖现场。

**先查看本次目录中的 report.txt**，其中包含固件、11 行判据和 7 个 ACT 候选模型的结果。若发生异常，共享日志前请去掉序列号和本机路径。

## 设计

端口 1 激励 −10 dBm，50 Ω，1–2 GHz 线性 11 点，TERM10，串扰项为零。全部轮次加载同一份 [tracking.s2p](tracking.s2p)，其中 S11=0.25+0.125j、S21=0.5−0.25j、S12=0.125j、S22=−0.125+0.1j。固定模拟器输入，改变误差项后完整修正的 S 参数也会改变。每轮依次单扫 RESP、ACT、MATC、ACT 复测，合计 44 次单扫。详细输入见 [plan.csv](plan.csv)，每项均分为实部和虚部。

| 轮次 | 条件和目的 |
|---|---|
| BASE | 检查单位校准、原始波量和 S2P 映射 |
| CANCEL | g=2、r=0.5、t=j。预测 ACT 相对原始值的 a1、b1、b2 系数依次为 0.5、1、−0.5j |
| TRACK | g=2、r=0.8+0.3j、t=0.7+0.2j，验证复数乘积 |
| DIRECT | TRACK 叠加 d=0.05+0.02j，区分方向性扣除顺序 |
| SOURCE | DIRECT 叠加 s=0.2−0.1j，检验源端反馈 |
| LOAD | 从 TRACK 出发，仅增加 l=0.15+0.1j，检验返回波 |
| JOINT | 联合 g、r、t、d、s、l，并令 b1、a2、b2 的响应跟踪分别为 0.7+0.2j、0.9−0.25j、1.3−0.1j |
| RX_SWAP | 相对 JOINT 仅换掉 b1、a2、b2 的响应跟踪，检验它们是否改变 ACT 或 MATC |
| REVERSE | 相对 JOINT 仅更换反向方向性、匹配与跟踪，检查 S 修正和 MATC 是否联动，以及 ACT 是否误用端口 2 源匹配 |
| PHASE | 随频点同时改变正反向复数误差项，检查复数计算 |
| END | 恢复单位校准，排查基线漂移 |

## 计算方法

以 R、A、B 表示本次扫描 a1、b1、b2 的 RDATA。g 为 ResponseTracking(a1)，r 为 ReflectionTracking(1,1)，t 为 TransmissionTracking(2,1)，d 为 Directivity(1,1)，s 为 SourceMatch(1,1)，l 为 LoadMatch(2,1)。预测使用 terms.csv 中实际回读的系数。每项设定值和回读值相对计划的绝对误差不得超过 1e−6。

- RESP 的每个波独立除以对应的 ResponseTracking。
- ACT 主模型 PRODUCT 假设以下关系成立。

```text
b1 = (A − d R) / (g r)
a1 = R / g + s b1
b2 = B / (g t)
a2 = l b2
```

- MATC 保留 ACT 的 a1，置 a2=0，按修正后的 S11 和 S21 分别乘以 a1 预测 b1 和 b2。
- S 的预测使用双向 RDATA。每个激励方向先从反射比中扣除方向性并除以对应反射跟踪，传输比除以传输跟踪，得到出射波矩阵 B。每列的激励端入射波为 1 加源匹配与当地出射波的乘积，接收端入射波为负载匹配与当地出射波的乘积，组成矩阵 A。求解 B = S A。计算不使用仪器修正后的 S 作为主模型输入。
- MATC_local 单独用实测 ACT 入射波与实测 MATC 模式下的 S 参数复算。两次扫描先各除以本扫原始 R，避免跨扫描公共相位影响。若 MATC 偏差大而 MATC_local 偏差小，应先检查 ACT 或 S 的预测。

| ACT 候选 | 相对 PRODUCT 的改变 |
|---|---|
| D_AFTER_R | b1=(A/r−dR)/g |
| D_AFTER_G | b1=(A/g−dR)/r |
| RX_LOCAL | b1=(A−dR)/ResponseTracking(b1)，b2=B/ResponseTracking(b2) |
| NO_G | b1 与 b2 省略共同的 g 除数 |
| SOURCE_MINUS | a1=R/g−s b1 |
| LOAD_FROM_SR | a2=SourceMatch(2,2) × b2 |

## 判定和复算

结果写入 `experiments/PW05/runs/时间戳_PT编号/`。无需重连仪器就能在仓库根目录复算。将参数改为具体目录。

```powershell
uv run python experiments/PW05/run.py --replay "experiments/PW05/runs/替换为本次目录名"
```

- 输入为 samples.csv（3872 行复数测量）、terms.csv（1936 行设置与回读）和可选的 run.json。回放重写派生报告，保留采集输入。io.txt 只用于本机排障，默认忽略。
- summary.csv 按轮次给出最大误差。points.csv 逐频点汇总，details.csv 含复数预测和观测值。candidates.csv 按两次 ACT、全部频点的最大误差排序。候选可全部被拒绝，不强行指定最优解。
- S 使用复数差的绝对值，功率波使用复数差的绝对值除以本扫 |R|，并非 dB。阈值均为 1e−4，仅用于此实验。CONSISTENT 表示符合待测公式，DEVIATION 表示至少一项超阈值。ACT 候选 FIT 只针对 ACT。
- 若原始输入、ACT 复测或首尾基线不稳定，整轮实验标记 CHECK，暂停判定。原始数据残缺、重复、非有限或误差项回读异常会中止分析。退出码 2 表示存在偏差或检查项未通过（也可能是命令行参数错误）。
- 离线测试使用模拟 SCPI 接口、独立消元法、单精度舍入和跨扫描相位偏移，并注入错误运算和坏数据。不能用离线测试输出代替 Keysight 结果。仅限双端口、单源、TERM10，人工改变相关的校准项用于识别软件行为。

在根目录执行 `uv run python -c "from experiments.PW05.model import export; export()"` 可重建测试计划和 S2P 文件。
