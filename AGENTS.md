# PowerWave 实验维护约定

本项目的代码、测试向量、模拟器测量数据和分析结果统一维护在 [fishbupt/PowerWave](https://github.com/fishbupt/PowerWave)。

- PW01 保留根目录现有入口和数据路径。后续实验可按编号建立子目录，如 `experiments/PW02/`，同步更新 README 的实验索引。
- 提交实验时说明仪器型号、固件、通道、误差模型、激励端口、变更的误差项和判据。将实测、模拟器采集、理论预测与拟合回放数据明确区分。
- 保留输入数据和复算命令。不同配置或新一轮采集使用独立目录，避免覆盖已有基线。
- 仓库公开。提交前检查仪器序列号、机器路径和凭据，保留复算所需的测量值。原始通信日志默认忽略。
- 使用 uv 运行 Python。修改 PW01 后在根目录执行 `uv run python test_offline.py` 和 `uv run python power_wave.py --replay PW01_A209505`，检查回放结果和版本差异。新增实验应提供相应的离线检查。
