# Lenovo LJ2405D 在 Apple Silicon 上的驱动验证

Apple Silicon · macOS 27 · CUPS 2.3 · USB

**推荐使用原版 brlaser 的 arm64 过滤器和专用测试 PPD。** 2026-12-20 在 macOS 27.0.1 上实测，原版已通过 A4、600 dpi 单面和双面短文本、预览中文图文打印、三页双面、连续多份和 USB 重连。保留联想默认队列，应用中手动选择 `LJ2405D_ARM_Test`。四角净距、长文档、其他纸型和 macOS 28 仍待验证。

详见 [LJ2405D 驱动分析与研究过程](LJ2405D-驱动分析与研究过程.md)，包括中间实验、纸面结果、Git 改动位置及下一步测试计划。

## 一键构建

在仓库根目录运行。首次检出需要初始化子模块。已初始化的工作区直接运行 `./build.sh` 即可。需要 macOS、Xcode 命令行工具、CMake 和系统 CUPS 工具，构建本身不依赖联想驱动或 Rosetta。

```sh
git submodule update --init third_party/brlaser
./build.sh
python3 research/compare.py --baseline --build-dir build
```

[构建脚本](build.sh) 从固定提交导出临时副本，先编译上游并运行单元测试，再应用 [C++ 补丁](research/lj2405d-600dpi.patch)、编译试验版并同步修改 PPD。构建不改动子模块，未提交的子模块修改不会参与构建。默认产物如下。

| 版本 | 过滤器 | 配套 PPD |
|---|---|---|
| 原版 | `build/stock/rastertobrlaser` | `build/stock/brl2300d.ppd` |
| LJ2405D 适配版 | `build/trial/rastertobrlaser` | `build/trial/lj2405d.ppd` |

`build/brdecode` 用于离线解码。也可运行 `./build.sh 新目录`，复验时传入相同的 `--build-dir`。再次运行脚本会更新它创建的输出目录。改动补丁后请重新构建。省略 `--build-dir` 时，对比脚本会调用同一构建脚本，在临时目录重新构建。

**仅供测试**。此命令不安装、不打印。PPD 保留上游的系统过滤器路径，尚未配置为正式安装包。对比脚本直接调用对应的可执行文件。不要将这些 PPD 直接添加到系统队列。

## 为什么选 brlaser

- **现有联想驱动**。测试队列 `Lenovo_LJ2405D` 的 PPD 为 4.0.6。系统调用 `rastertobrother2300` 4.0.1（x86_64 和 i386）及 `commandtobrother` 4.5.2（x86_64），均无 arm64。当前通过 Rosetta 运行。[苹果公告](https://support.apple.com/zh-cn/102527)将通用支持截止在 macOS 27，28 的旧游戏例外不涵盖它们。[联想驱动列表](https://www.lenovoimage.com/index.php/services/servers_drivers?OS=%E5%85%A8&ProCode=48001751&baseclass=&cat_id=2&key_words=)中适配 LJ2405D 的 Mac 包未标明原生 arm64。
- **Brother 官方驱动**。HL-L2300D 可作为候选。过滤器名称和下面的协议实验提供了线索，尚无证据证明两台机器完全等同。[Brother 的 Apple Silicon 更新计划](https://support.brother.com/g/b/faqend.aspx?c=us&faqid=faq00100873_000&lang=en&pfs=1&prod=hll2300d_us_eu_as)列出的打印驱动预计更新时间为 2027 年 9 月。届时可查[下载页](https://support.brother.com/g/b/downloadtop.aspx?c=us&lang=en&prod=hll2300d_us_eu_as)，用 `file` 核对实际过滤器架构。此时间表没有承诺兼容联想 USB 设备。本次未安装或运行 Brother 官方驱动。
- **开源驱动**。[Owl-Maintain/brlaser](https://github.com/Owl-Maintain/brlaser) 支持 HL-L2300D 和 HL-2260D，未单列 LJ2405D。两个候选 PPD 的打印参数相同，差异集中在型号标识。选用 `brl2300d.ppd`，基于 6.2.8、提交 [edf2770](https://github.com/Owl-Maintain/brlaser/tree/edf2770c4573973d5b90ce57ec407e675348c196) 做实验。子模块保持上游原样，补丁只应用于临时副本。上游代码许可见 [COPYING](third_party/brlaser/COPYING)。
- **备选**。如果后续 macOS 无法加载这类 CUPS 过滤器，可把已验证的驱动部署到独立 Linux 打印服务器，用 IPP 共享。前提是服务器能直接通过 USB 驱动这台打印机。普通 USB 转网口设备未必能完成光栅转换。

## 离线对比

系统 `cupsfilter` 将同一份合成 PDF 按各自 PPD 光栅化，再分别调用联想、原版 brlaser 和实验版过滤器。三者输出都能由上游 `brdecode` 解成单色 PBM。两组样稿分别是左上角短文本和每页 63 行的密集文本，每组两页，各试三种装订方式。没有读取真实打印任务。

| 项目 | 联想原驱动 | 原版 brlaser | 实验版 |
|---|---|---|---|
| 输入光栅 | 8 位 | 1 位 | 1 位 |
| 进入页面数据 | PJL 进入 PCL，ESC *b1030m | 相同 | 相同 |
| A4 可打印区域，单位 pt | 12 12 583 830 | 8 8 587 826 | 与联想一致，每行左侧补 3 个零字节 |
| 单面、长边、短边指令 | ESC &l0S、1S、2S | 0S、2S、2S，长边背面旋转 | 0S、1S、2S，取消 PPD 背面旋转 |
| 常规分块、页尾 | 首块 128 行，换页 | 64 行，1030M 后换页 | 128 行上限，保留上游 1030M 后换页 |

原版短文本第一页的首个墨点包围框左上角为 (84,14)，联想为 (75,47)。只改 A4 区域时变成 (51,47)，所以在 600 dpi 下补 24 像素。这些是解码图像坐标，纸面净距仍待测量。原版和初版实验补丁的双面翻页方向均已实测正确。

**实验版通过 12/12 个解码页面 SHA-256 比较及 6/6 个装订指令检查。** [原始记录](research/baseline.txt)每行依次为样稿、模式、驱动、指令、两页摘要。`stock` 是上游对照，`trial` 是实验版。上游 4 个单元测试全部通过。两个构建均经 `file` 确认为 arm64。PPD 用 `cupstestppd -I filters` 检查结构，跳过尚未安装的过滤器路径。

**验证边界**。两种驱动的作业头、纸盒选择、压缩字节流仍有区别。PBM 相同无法证明固件接收、出纸方向或边缘裁切正常。也不能从 PCL 入口推断通用 PCL 驱动可用。基础对比只覆盖文本。扩展测试见下文。[实验补丁](research/lj2405d-600dpi.patch)仅接受带专用 PPD 标记的 A4、600 dpi 光栅。标记用于核对配置，不能识别物理设备。当前精简版只做过离线验证。

## 离线复现

在仓库根目录运行。依赖 Python 3、Git、CMake、Xcode 命令行工具和 macOS CUPS 工具（含 ppdc、cupsfilter、cupstestppd）。无需管理员权限。

```sh
git submodule update --init third_party/brlaser
python3 research/compare.py
```

默认调用已安装的联想过滤器做实时对照。没有 Rosetta 或联想驱动时，可运行下行命令使用本次留存的摘要。系统字体或光栅器变化也可能导致摘要不同，需检查实际差异。

```sh
python3 research/compare.py --baseline
```

## 扩展离线验证

在 macOS 上用 uv 运行 [样稿生成器](research/samples.py)，首次运行需获取 ReportLab 和 Pillow。样稿使用系统华文黑体，生成在 `output/pdf/`，不提交 Git。以下命令不会出纸。

```sh
uv run research/samples.py
python3 research/compare.py --baseline --build-dir build --extended
python3 research/test_queue_safety.py
```

扩展检查包括标定、中文灰阶、三页双面末面空白、A/B 单页，以及实验版拒绝错误机型标记、纸型和分辨率。去掉 `--baseline` 可以实时对照联想过滤器，额外核验标定页解码摘要。最后一条命令用模拟队列检查回退逻辑。

生成样稿后，`--extended` 与 `--export-stock 新目录` 组合会同时导出各参与驱动的 `calibration-*.prn`。纸面比较须使用同一份 `calibration.pdf` 和 100% 缩放，量取 100 mm 标尺及四角长线交点到纸边的距离。交点设计净距为 10 mm。

## 原始作业测试

**第一阶段只验证打印数据，保留原有队列和驱动。** 本机 `man lpr` 的 `-l` 表示数据已经排好版，直接发送，等价于 `-o raw`。打印队列仍负责 USB 传输。此步骤不依赖另一个安装好的过滤器。若系统拒绝 raw 作业，停止并检查，不要去掉 `-l` 重试。

1. 查看现有队列，确认目标仍为 LJ2405D、无在途作业、纸盒有 A4 普通纸。以下只生成三个原版样稿，不会出纸。改用 `--export` 可导出实验版。导出目录必须尚不存在。

   ```sh
   lpstat -p Lenovo_LJ2405D -d
   lpstat -o Lenovo_LJ2405D
   samples="$(mktemp -d)/samples"
   python3 research/compare.py --baseline --export-stock "$samples"
   ```

2. 以下命令**会实际出纸**。先只发单面一张，预期左上角出现 FIRST TOP LEFT 1。观察有无乱码、空白、多出纸或偏移。异常时在打印中心只取消本次任务，停止后续测试。无需恢复驱动。

   ```sh
   lpr -P Lenovo_LJ2405D -l "$samples/single.prn"
   ```

3. 单面正常后，先测试长边，沿书脊方向翻页。确认背面 SECOND TOP LEFT 2 正立，再测试短边，沿上边翻页。每个任务应使用一张纸。三次正常合计三张。

   ```sh
   lpr -P Lenovo_LJ2405D -l "$samples/long.prn"
   ```

   ```sh
   lpr -P Lenovo_LJ2405D -l "$samples/short.prn"
   ```

## 备份和回退

安装前先确认原队列 `Lenovo_LJ2405D` 为默认、连接本机 LJ2405D USB 且空闲。以桌面用户运行，勿对整个脚本使用 sudo。备份脚本默认从 `$HOME/Downloads/LenovoPrinterDrivers_4.0.3.dmg` 读取安装包，也可传入文件路径。

```sh
./research/backup.sh
python3 research/test_queue.py stage
```

[备份脚本](research/backup.sh)在用户主目录创建私有目录，保存安装包、驱动归档、PPD、设备信息及可用的用户偏好。确认归档检查和 SHA-256 校验全部通过。安装包和当前 PPD 版本字段不同，尚未验证用 DMG 完整恢复。`stage` 仅在 `build/` 生成专用 PPD 并检查结构。

### 建立独立队列

以下安装操作会请求 macOS 管理员验证。[队列脚本](research/test_queue.py)默认安装原版过滤器至 `/Library/Printers/LJ2405D_ARM_Test/`，用专属 PPD 建立同一 USB URI 上的不共享队列，仅提供 A4、600 dpi。已存在同名队列或目录时会停止。`install --variant trial` 仅用于另行验证实验版。

```sh
python3 research/test_queue.py install
python3 research/test_queue.py check
```

一次只使用一个队列。在“预览”选择 `LJ2405D_ARM_Test`，用 `quality.pdf` 测试单面图文，`duplex.pdf` 测试三页长边和短边，`job-a.pdf` 和 `job-b.pdf` 测试份数和顺序。直接打印 PDF，不使用 raw。macOS 可能把上次使用的打印机设为默认，应用打印后检查 `lpstat -d`。若已变为测试队列，运行下行命令恢复联想默认值。

```sh
python3 research/test_queue.py restore-default
```

### 卸载测试队列

异常时只取消测试任务，切回原队列。确认两队列空闲且默认值已恢复，再运行以下命令。仅移除测试队列及专用过滤器，保留备份。不要重置打印系统或覆盖联想目录。

```sh
python3 research/test_queue.py remove
```

## 实机结果

| 测试 | 结果 |
|---|---|
| 初版实验补丁 raw 短文本 | 单面、长边、短边通过，共 3 张 |
| 原版 raw 短文本 | 三种模式通过，共 3 张 |
| 标定页 | 联想和原版都出现倾斜，检查纸盒后原版复测改善。100 mm 标尺实测 100 mm，四角净距未量 |
| 原版专用队列 | 预览单面中文、细线、灰阶和位图通过。三页长短边双面各 2 张，末页背面留白 |
| 连续任务与重连 | 按顺序出纸 A、A、B，USB 重连后 B 正常 |

原版使用上游双面策略。实验版保留在仓库供对照。CUPS 在添加队列时已提示传统驱动将被弃用，当前结果仅适用于实测系统。
