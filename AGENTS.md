# LJ2405D 驱动验证

目标是在 Apple Silicon 上验证原生 arm64 的 brlaser。先读 [README.md](README.md)，实验依据和测试顺序见[研究记录](LJ2405D-驱动分析与研究过程.md)。

## 修改与验证

- 保持 `third_party/brlaser` 为固定版本的上游对照。`build.sh` 从提交导出临时副本，忽略子模块工作区改动。
- C++ 适配写入 `research/lj2405d-600dpi.patch`，PPD 调整写入 `build.sh`。双面指令与 PPD 背面旋转须配套验证。测试队列默认用未打补丁的原版过滤器，24 像素补偿只用于实验版。
- 首次检出运行 `git submodule update --init third_party/brlaser`。改动后在仓库根目录运行 `python3 research/compare.py --baseline`，自动临时构建并运行上游测试和离线对比。
- 当前预期通过 12 个页面摘要和 6 个装订指令检查。差异先查样稿、字体和光栅化环境，勿直接覆盖 `research/baseline.txt`。扩展验证先执行 `uv run research/samples.py`，对比命令加 `--extended`。

## 实机与数据

- 默认只做离线验证。实际出纸、安装驱动或更改队列前须有用户明确授权。不要直接安装构建生成的 PPD，保留联想驱动和原默认队列。使用 `research/test_queue.py` 管理测试队列，应用打印后用 `lpstat -d` 核对默认值。
- 分开记录离线、raw 出纸和应用打印结果。raw 作业被拒时停止，勿去掉 `-l` 重试。
- 使用合成样稿。个人文档、打印数据、设备标识、原始日志及备份均留在本地。
