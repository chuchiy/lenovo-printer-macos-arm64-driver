# Lenovo LJ2405D 在 Apple Silicon 上的驱动验证

Apple Silicon · macOS 27 · CUPS 2.3 · USB

**第一阶段实机验证通过。** LJ2405D 已正常打印 ARM64 实验版 brlaser 生成的 A4、600 dpi 单面、长边和短边双面短文本。实测借用现有队列发送原始数据，尚未安装新驱动。未经修改的上游版本、应用打印、精确定位和长文档仍待实机验证。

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
| 常规分块、页尾 | 首块 128 行，换页 | 64 行，1030M 后换页 | 128 行上限，直接换页 |

原版短文本第一页的首个墨点包围框左上角为 (84,14)，联想为 (75,47)。只改 A4 区域时变成 (51,47)，所以在 600 dpi 下补 24 像素。这里比较的是解码图像坐标，纸面还要实测。两套双面策略可能产生相同纸面效果，实验版选取与联想相同的指令便于对照。

**实验版通过 12/12 个解码页面 SHA-256 比较及 6/6 个装订指令检查。** [原始记录](research/baseline.txt)每行依次为样稿、模式、驱动、指令、两页摘要。`stock` 是上游对照，`trial` 是实验版。上游 4 个单元测试全部通过。两个构建均经 `file` 确认为 arm64。PPD 用 `cupstestppd -I filters` 检查结构，跳过尚未安装的过滤器路径。

**验证边界**。两种驱动的作业头、纸盒选择、压缩字节流仍有区别。PBM 相同无法证明固件接收、出纸方向或边缘裁切正常。也不能从 PCL 入口推断通用 PCL 驱动可用。未覆盖灰度、图片、中文细线、奇数页、多份、其他纸型、其他分辨率、耗材状态或 macOS 28 系统集成。[实验补丁](research/lj2405d-600dpi.patch)固定了 600 dpi 偏移，正式使用前应将改动限制到本机型和验证过的模式。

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

## 第一张测试页

**第一阶段只验证打印数据，保留原有队列和驱动。** 本机 `man lpr` 的 `-l` 表示数据已经排好版，直接发送，等价于 `-o raw`。打印队列仍负责 USB 传输。此步骤不依赖另一个安装好的过滤器。若系统拒绝 raw 作业，停止并检查，不要去掉 `-l` 重试。

1. 查看现有队列，确认目标仍为 LJ2405D、无在途作业、纸盒有 A4 普通纸。以下只生成三个文件，不会出纸。导出目录必须尚不存在。

   ```sh
   lpstat -p Lenovo_LJ2405D -d
   lpstat -o Lenovo_LJ2405D
   samples="$(mktemp -d)/samples"
   python3 research/compare.py --baseline --export "$samples"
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

第一阶段无需卸载、覆盖或恢复任何驱动。建议在安装测试队列或升级系统之前，把原安装包和配置另存一份。下面是这台 Mac 的可选备份命令，备份放在用户目录下，包含个性化设置和设备信息，请勿提交到 Git。

```sh
(
  set -eu
  umask 077
  backup="$(mktemp -d "$HOME/LJ2405D-backup.XXXXXXXX")"
  echo "$backup"
  cp /etc/cups/ppd/Lenovo_LJ2405D.ppd "$backup/"
  cp "$HOME/Downloads/LenovoPrinterDrivers_4.0.3.dmg" "$backup/"
  cp "$HOME/.cups/lpoptions" "$backup/"
  cp "$HOME/Library/Preferences/com.apple.print.custompresets.forprinter.Lenovo_LJ2405D.plist" "$backup/"
  lpstat -v Lenovo_LJ2405D > "$backup/device.txt"
  lpstat -d > "$backup/default.txt"
  lpoptions -p Lenovo_LJ2405D > "$backup/options.txt"
  ditto -c -k --keepParent /Library/Printers/Lenovo "$backup/Lenovo.zip"
  unzip -tq "$backup/Lenovo.zip"
  (cd "$backup" && shasum -a 256 * > SHA256SUMS)
)
```

本机安装包文件名为 4.0.3，队列 PPD 为 4.0.6，两者版本字段不同。保留当前文件副本便于比较，尚未验证仅重新安装此 DMG 能否完整还原。备份 Intel 驱动无法恢复 macOS 28 移除的翻译能力。

**第二阶段验证应用打印**。通过第一阶段后，再为实验版建立独立过滤器路径与专属 PPD，指向同一个 USB URI，队列建议命名为 `LJ2405D_ARM_Test`。应先核对路径、所有权、执行权限和签名，再由 CUPS 做完整检查。构建生成的 PPD 沿用上游过滤器路径，不可直接安装。保持原默认队列，只在打印对话框里手动选择测试队列，一次只用一个队列。验证预览、中文 PDF、灰阶图、四角定位线、奇数页双面及连续作业。若出错，取消测试任务，切回原队列，只移除新建的测试队列和专用文件。不要重置打印系统或覆盖联想目录。

| 实机记录 | 结果 |
|---|---|
| 实验版单面、长边、短边 | 通过，共 3 张纸，5 个印面 |
| 原版 brlaser 对照 | 待测，当前 --export 只导出实验版 |
| 应用打印、页面位置、灰阶、连续作业 | 待测 |
