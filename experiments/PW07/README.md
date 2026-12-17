# PW07 · 参考接收机原始波跟随哪个端口的功率？

本实验直接读取 N5247B Simulator 在标准 S 参数模式下的四路参考接收机复数 RDATA，检验幅度跟随规律和各路读数相位。PW06 中两个端口均为 −10 dBm，复比值为 1 只能说明等幅同相。PW07 将两个端口设为不同功率，并直接检查每一个复数的辐角。

## 一次运行

目标固件 A.20.95.05。使用安装了 Keysight IO Libraries、Python 3.10+ 和 uv 的 Windows 主机，确认本机 HiSLIP 指向模拟器。先保存需要保留的状态，恢复为仅有默认 S11、修正关闭、内部触发的标准 CH1。仓库使用英文路径。在仓库根目录运行：

```powershell
git pull --ff-only
uv run --with pyvisa python .\experiments\PW07\run.py --sim
```

默认地址为 `TCPIP0::127.0.0.1::hislip0::INSTR`，如需更换编号可追加 `--visa TCPIP0::127.0.0.1::hislip1::INSTR`。不需要事先运行 PW06，不需要手动修改功率。

脚本不执行 Preset，不写 CalSet 或误差项。它加载 [PW06 的 11 点 S2P](../PW06/tracking.s2p)，修改全局 Dummy DUT、关闭仿真噪声，设置 CH1 为 1～2 GHz 线性扫描，关闭平均和功率耦合，新增六条测量。正常结束后 P1、P2 均为 −10 dBm，耦合关闭，扫描保持 Hold。原状态不会自动恢复。

## 两个假设

`ai,j` 的 i 是参考接收机所属端口，j 是当前激励端口。以 A 组为例，P1 为 −10 dBm，P2 为 −20 dBm。下表给出四路预期读数，单位为 dBm。

| 假设 | a1,1 | a2,1 | a1,2 | a2,2 |
|---|---:|---:|---:|---:|
| RECEIVER_PORT，跟随 i | −10 | −20 | −10 | −20 |
| SOURCE_PORT，跟随 j | −10 | −10 | −20 | −20 |

B 组交换两个端口的功率。C、D 组用 −10 与 −30 dBm，E、F 组用 −10 与 0 dBm，均含两个方向。最前和最后各测一组两端口均为 −10 dBm 的对照。每组两次单扫，扫描前后检查功率回读、耦合开关、校准及仿真噪声状态。

## 读报告

终端表格展示每组首次单扫在 1 GHz 的“功率/相位”。最终结论使用全部 16 次单扫、11 个频点、4 路接收机，共 704 个复数样本。其中 264 个样本来自功率不同且接收机与激励端口不同的条件，可以区分两种假设。

- **AMPLITUDE** 采用 $20\log_{10}|a|$ 与功率回读值比较。全部样本的最大误差不超过 0.01 dB，且能排除另一个假设时，输出 RECEIVER_PORT 或 SOURCE_PORT。主动参考路不符合设定值时输出 ACTIVE_REFERENCE_MISMATCH，其他情况输出 OTHER。
- **PHASE** 直接计算 $\arg(a)$，单位为度。全部样本的最大绝对相位不超过 0.01° 时输出 ZERO。若为 NONZERO，报告最大偏差的位置。即使两路共同偏移 30°，也能检出。
- **INCONCLUSIVE** 表示存在无效或近零参考波，或 S21、S12 的原始复数与输入文件偏差超过 0.0001。功率回读偏离请求值超过 0.001 dB 或状态异常时直接中止。

这些门限用于无噪声模拟测试。本轮使用默认相位设置，不启用源相位控制。结论仅涵盖所测功率、频点、Dummy DUT 和固件，不能外推到施加相位偏置后或真实仪器上的行为。

## 输出与离线复核

每次在 `experiments/PW07/runs/<时间戳_随机码>/` 新建目录。可直接分享 `report.txt`。逐点的 `samples.csv` 含复数、幅度、相位、两个假设的偏差和 DUT 对照误差。保留 `run.json` 和 `scans.jsonl` 用于回放。`io.txt` 含本机路径，仅用于本地排错。运行目录默认不提交。

```powershell
uv run python .\experiments\PW07\run.py --plan
uv run python .\experiments\PW07\test_pw07.py
uv run python .\experiments\PW07\run.py --replay ".\experiments\PW07\runs\本次目录名"
```

离线测试使用合成应答。回放会重新生成 report.txt 和 samples.csv。功率耦合与独立端口设置见 [Keysight Source SCPI](https://helpfiles.keysight.com/csg/NA520xA/Programming/GP-IB_Command_Finder/source.htm)。
