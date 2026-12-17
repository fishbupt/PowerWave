# PW06 · 双端口 8 项与 10 项误差模型互转验证

本实验检查两个问题。给定两个误差盒和开关项，换算得到的 10 项是否与独立 SOLT 一致？从这 10 项反解后，能否恢复原开关项、相对尺度和 DUT 的四个复数 S 参数？

**[首轮 Simulator 报告与分析](results/run01/)**　TERM10 与按校准开关项重建的 8 项对照通过 11/11。按实际四波复算的 5 个可解点均与 TERM8 输出吻合。由于开关项与预设不符，跨模型结论仍为 INCONCLUSIVE。已有数据可运行 `uv run python experiments/PW06/diagnose.py P620394B1BFB` 只读复核。

## 运行

在仓库根目录使用 Python 3.10+ 和 uv。离线验证只用标准库。在线命令先执行离线验证，通过后才连接模拟器。

```powershell
git pull --ff-only
uv run python .\experiments\PW06\run.py --offline
uv run --with pyvisa python .\experiments\PW06\run.py --sim
```

在线实验面向 N5247B Simulator，目标固件 A.20.95.05。使用装有 Keysight IO Libraries 的 Windows 主机，仓库放在英文路径下。确认本机 HiSLIP 指向模拟器，默认地址为 `TCPIP0::127.0.0.1::hislip0::INSTR`，可用 `--visa` 更换本机编号。先保存已有状态，使用默认的未校准标准 S 参数 CH1、内部触发。无需手动建 CalSet、加迹线或切换模型。

脚本不执行 Preset。它会替换全局仿真 DUT、关闭仿真噪声、修改 CH1，新增 12 个测量和一个随机命名的 Full 2P+ CalSet。正常结束时该校准集回到单位系数，通道为 TERM10、ACT、Hold。已有 CalSet 不改动。中断时保留已写入的数据与现场，不自动恢复。

## 1. 用独立测量检验两个转换方向

[reference.py](reference.py) 从原始信号流方程出发，每个方向解一个 8 元复数线性方程组。正向约束为 $a_0=1, a_3=\Gamma_F b_3$，反向为 $a_3=1, a_0=\Gamma_R b_0$。两侧各有两个误差盒方程，DUT 有两个散射方程。参考求解器不使用待验证的转换公式。

对虚拟开路、短路、负载和直通分别求解。每个方向把开路、短路、负载的反射读数记为 $O,H,L$，直通的反射与传输读数记为 $M,T$。令 $p=O-L,n=H-L$，由标准件求五个系数。

$$
E_D=L,\quad E_S=\frac{p+n}{p-n},\quad E_R=p(1-E_S),
$$

$$
u=\frac{M-E_D}{E_R},\qquad E_L=\frac{u}{1+E_S u},\qquad E_T=T(1-E_S E_L).
$$

[model.py](model.py) 实现被测公式。$k=\varepsilon_{10}/\varepsilon_{23}$，$g=\varepsilon_{23}$。串扰设为零。只比较比值时，公共尺度 $g$ 无法唯一确定。

| 报告项 | 比较对象 |
|---|---|
| 8to10 | 8 项加两开关项换算的十个系数与独立 SOLT 解 |
| 10to8 | 从 SOLT 反解的两组方向性、源匹配、反射跟踪，以及 $k,\Gamma_F,\Gamma_R$ 与输入真值 |
| 8coeff | 给定合成数据的已知 $g$ 后，逐项比较八个误差盒系数和两个开关项 |
| roundtrip | SOLT 的 10 项经 10→8→10 后的系数偏差，作为辅助检查 |
| S10、S8 | 两种修正各自与已知 DUT 比较，8 项使用节点求解器产生的真实四波输入 |
| scale | 改用 $g=0.67+0.38j$ 后的 S 参数与 DUT 比较 |

每列均取复数差的最大模，门限为 $10^{-11}$。另用固定种子 80610 随机生成 1000 组复误差盒、开关项和非互易 DUT。负对照要求检出正向传输跟踪乘 1.01、开关项互换、校准后终接改变。最后一种应观察到旧 10 项偏离而实时四波修正仍准确。见[离线报告](offline_report.txt)，其中无仪器采集数据。

## 2. 固定用例与模拟器对照

默认 DUT 为 $S_{11}=0.2+0.1j$、$S_{21}=0.65-0.2j$、$S_{12}=0.12-0.04j$、$S_{22}=-0.15+0.08j$。端口 1、2 逐次激励，−10 dBm，1～2 GHz 线性 11 点。每个频点代表一组误差条件。[tracking.s2p](tracking.s2p) 存放嵌入误差后的原始比值，四列复数顺序为 S11、S21、S12、S22。具体系数见 [CASES](reference.py)。

| GHz | 用例 | 检验重点 |
|---|---|---|
| 1.0 | UNITY | 单位误差盒，开关项为零 |
| 1.1、1.2 | GF、GR | 单独改变正、反向开关项 |
| 1.3 | K | 仅改变相对传输相位，反射跟踪保持 1 |
| 1.4 | NO_SWITCH | 非对称误差盒，开关项为零 |
| 1.5、1.6 | DF_GR、DR_GF | 左右方向性与对侧激励下的开关项配对 |
| 1.7、1.8 | F_ONLY、R_ONLY | 非对称误差盒叠加单向开关项 |
| 1.9、2.0 | JOINT、PHASE | 全复数误差及大相位差 |

脚本沿用 [PW02–04 的采集接口](../PW02_04/run.py)，依次执行六次独立单扫。

1. 单位 CalSet 下用 TERM10 确认输入。
2. 将独立 SOLT 得到的 10 项写入同一 CalSet，保持串扰为零、接收机响应跟踪为 1。依次选择 TERM10、TERM8、TERM8、TERM10。每次重新触发，等待完成并回读模型、校准状态和误差项。每次采集四条 S 参数的 RDATA、SDATA 及两个激励方向的八条接收机 RDATA。
3. 将本次创建的 CalSet 恢复为单位系数，再测一次 TERM10。

**判据分两层。** CalSet 回读绝对误差限为 $10^{-6}$，$k$ 的相对一致性门限为 $10^{-5}$，其他在线复数偏差门限为 $10^{-4}$。

- 第一层核对原始比值、单位校准、反解系数、TERM10 修正和重复性。另以回读系数推算负载侧参考波，得到重建结果与 TERM10 的偏差 `rebuilt8`。这个检查不依赖模拟器提供额外的参考波。
- 第二层用 TERM8 的 RDATA 独立复算四波比值和 $\Gamma_F=a_3^F/b_3^F,\Gamma_R=a_0^R/b_0^R$，对照 CalSet 反解值。再比较 TERM8 的 SDATA 与实时四波复算结果、目标 DUT 和 TERM10。此处脚本中的 `a2F` 表示端口 2 参考接收机 `a2,1`，对应信号流图的 $a_3^F$。

S2P 只规定四个比值，无法单独指定两个负载侧参考波。若 `switch` 超限，查看 `comparison.csv` 的 `gf_cal/gr_cal` 和 `gf_raw/gr_raw`。即使两种 SDATA 相等，终接条件未经证实也不判定为通过。遇到无效点按频点处理。模型切换被拒绝、通信失败或校准集改变则中止。

| 汇总 | 含义 |
|---|---|
| OFFLINE PASS | 算法通过合成标准件、DUT 及反例检验 |
| SIM PASS | 11 点均满足两层判据，仅表示本次观测与模型一致 |
| SIM INCONCLUSIVE | 存在缺失、原始波不自洽、重复性不足或开关项与假设不同 |
| SIM DEVIATION | 基准偏离或在可比较条件下有修正偏差，按各行状态定位 |

## 3. 结果与回放

每次生成独立的 `experiments/PW06/runs/<时间戳_标识>/`。优先查看 `report.txt`、`comparison.csv`。保留 `run.json` 和 `scans.jsonl` 用于离线回放，`terms.csv` 保存校准项设置与回读。通信日志 `io.txt` 仅本地排障，可能包含路径及序列号。完整回放只更新分析报告。退出码 0 表示通过，2 表示在线结论不足，3 表示偏离。

```powershell
uv run python .\experiments\PW06\run.py --replay ".\experiments\PW06\runs\本次目录名"
uv run python .\experiments\PW06\test_pw06.py
```

参考 [Keysight 的 8 项波量与切换说明](https://helpfiles.keysight.com/csg/NA520xA/S3_Cals/Guided_Power_Calibration.htm)、[误差模型 SCPI](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/Sense/Sense_Correction.htm) 和 [Marks 的开关项模型](https://www.nist.gov/publications/formulations-basic-vector-network-analyzer-error-model-including-switch-terms)。
