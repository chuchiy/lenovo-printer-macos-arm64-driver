# 在 Apple Silicon Mac 上用 brlaser 驱动联想 LJ2405D

用 USB 连接打印机，在 Mac 上编译 [brlaser 6.2.8](https://github.com/Owl-Maintain/brlaser/tree/edf2770c4573973d5b90ce57ec407e675348c196)，然后添加一台名为 **LJ2405D_ARM_Test** 的打印机。安装后可以直接从“预览”等应用打印，无需手动转换文件。

## 为什么要换用 brlaser

本项目实测的联想 LJ2405D 官方驱动（PPD 版本 4.0.6）中，负责转换打印页面的 `rastertobrother2300` 只有 Intel 版本。在 Apple Silicon Mac 上，它需要 Rosetta 才能运行。因此，即使系统仍能识别 USB 打印机，升级 macOS 后也可能无法打印。

- **macOS 27** 仍支持 Rosetta，但[升级到 macOS 27.0 后，系统不会自动恢复此前安装的 Rosetta](https://developer.apple.com/documentation/macos-release-notes/macos-27-release-notes#Rosetta)。如果要继续使用这版联想驱动，可能需要重新安装 Rosetta。
- **macOS 28** 将移除 Rosetta 对通用 Intel 软件的支持。[Apple 保留的兼容功能](https://support.apple.com/zh-cn/102527)仅适用于部分旧游戏，不涵盖打印驱动。这版联想驱动将无法再依靠 Rosetta 运行。

本项目使用原版 brlaser 的 **arm64 过滤器**转换页面，配套的 **PPD（打印机描述文件）**告诉 macOS 如何调用它。两者都要安装。新队列无需 Rosetta，可与原联想驱动共存。

| 适用范围 | 已验证的配置 |
|---|---|
| 电脑与系统 | Apple Silicon，macOS 27.0.1，CUPS 2.3 |
| 打印机 | 联想 LJ2405D，USB 直连 |
| 打印选项 | A4 普通纸，600 dpi，单面、长边双面、短边双面 |

其他机型、纸型、分辨率和 macOS 28 尚未验证。已安装本项目的用户可以直接跳到[日常打印](#日常打印)。

## 准备环境

打开打印机电源，连接 USB，放入 A4 普通纸。在“终端”中以当前登录用户执行命令。安装过滤器需要管理员权限，编译时无需管理员权限。

```sh
uname -m
xcode-select -p
git --version
cmake --version
python3 --version
command -v ppdc cupsfilter cupstestppd lpadmin lpstat lpinfo
```

- `uname -m` 应显示 `arm64`。Apple Silicon 上若显示 `x86_64`，请换用原生终端。
- 没有 Xcode 命令行工具时，运行 `xcode-select --install`，按提示安装后再继续。
- 若已安装 [Homebrew](https://brew.sh/)，可用 `brew install cmake python` 补齐缺少的工具。
- 最后一条命令应列出六个 CUPS 工具的路径。缺少工具时先检查系统环境。

## 一键构建

首次下载请用 Git 克隆仓库和固定版本的 brlaser 子模块。直接下载仓库 ZIP 会缺少子模块源码。

```sh
git clone --recurse-submodules https://github.com/chuchiy/lenovo-printer-macos-arm64-driver.git
cd lenovo-printer-macos-arm64-driver
```

已下载仓库的用户直接进入仓库根目录。从这里开始，后续命令都在该目录运行。

```sh
git submodule update --init third_party/brlaser
./build.sh
python3 research/test_queue.py stage
```

构建会运行上游测试并生成原版和实验版。确认测试通过、过滤器显示 `arm64`，且最后一条命令的 PPD 检查通过。此时还没有安装或打印。

| 安装要用的文件 | 用途 |
|---|---|
| `build/stock/rastertobrlaser` | 原版 arm64 过滤器 |
| `build/LJ2405D_ARM_Test-stock.ppd` | 指向专用过滤器路径的 LJ2405D 描述文件 |

请勿直接添加 `build/stock/brl2300d.ppd`，其中仍是上游的过滤器路径。日常安装不需要 `build/trial/` 中的实验版。

## 安装驱动

先查看本机的打印队列和默认打印机。记下原默认值，等正在打印的任务完成。设备地址可能包含序列号，请勿公开完整输出。

```sh
lpstat -p -d
lpstat -v
```

**以下两种方式选一种。** 如果已经有 `LJ2405D_ARM_Test`，请先[检查安装](#检查安装)，不要重复添加。

### 方式 A　已有联想默认队列

这条路径已在实机验证。原队列名须为 `Lenovo_LJ2405D`，且为当前默认打印机。检查设备地址以 `usb://Lenovo/LJ2405D` 开头，第二条命令应无待处理任务。

```sh
lpstat -v Lenovo_LJ2405D
lpstat -o Lenovo_LJ2405D
```

如需保存原驱动及配置，可先按[备份和回退](#备份和回退)操作。随后执行以下命令，在 macOS 系统弹窗中完成管理员验证。**不要给 Python 脚本加 sudo。**

```sh
python3 research/test_queue.py install
python3 research/test_queue.py check
```

看到 `Test filter and queue verified.` 即可跳到[日常打印](#日常打印)。脚本沿用原队列的 USB 地址，另建一个不共享的队列，保留原联想驱动及配置。

### 方式 B　没有联想队列或队列名称不同

可直接使用 CUPS 发现的 USB 地址。此路径使用同一套过滤器和专用 PPD，尚未在全新系统上独立验证。无需先安装联想驱动。

先确认只连接了一台 LJ2405D。下面的命令只查找设备。应看到一行以 `direct usb://Lenovo/LJ2405D` 开头的结果。无结果时先检查电源和 USB 连接。

```sh
lpinfo -v | grep -F 'usb://Lenovo/LJ2405D'
```

确认后整体复制执行下面的命令。它会重新读取完整地址，包括设备序列号，并检查队列名称和安装目录是否已被占用。任何一步报错都应先停止排查。

```sh
(
  set -eo pipefail
  queue=LJ2405D_ARM_Test
  dir="/Library/Printers/$queue"
  ppd="build/$queue-stock.ppd"
  uri="$(lpinfo -v | awk '$1 == "direct" && $2 ~ /^usb:\/\/Lenovo\/LJ2405D(\?|$)/ {print $2; n++} END {if (n != 1) exit 1}')"
  if lpstat -p "$queue" >/dev/null 2>&1 || [ -e "$dir" ] || [ -e "/etc/cups/ppd/$queue.ppd" ]; then
    echo "队列或目录已存在，停止安装。"
    exit 1
  fi
  python3 research/test_queue.py stage
  sudo mkdir -m 755 "$dir"
  sudo install -o root -g wheel -m 755 build/stock/rastertobrlaser "$dir/rastertobrlaser"
  cupstestppd "$ppd"
  lpadmin -p "$queue" -D "$queue" -v "$uri" -P "$ppd" -o printer-is-shared=false -E
)
```

## 检查安装

两种安装方式都可用以下命令检查，无需出纸。方式 B 请用这里的命令，脚本的 `check` 子命令还会核对原联想队列。

```sh
lpstat -p LJ2405D_ARM_Test -d
lpstat -v LJ2405D_ARM_Test
lpoptions -p LJ2405D_ARM_Test -l | grep -E '^(PageSize|Resolution|Duplex)/'
file /Library/Printers/LJ2405D_ARM_Test/rastertobrlaser
cupstestppd /etc/cups/ppd/LJ2405D_ARM_Test.ppd
```

确认队列已启用、USB 地址对应 LJ2405D、纸型为 A4、分辨率为 600 dpi，并能看到双面选项。过滤器应显示 `arm64`，PPD 检查应通过。安装后无需保留终端窗口，系统会从 `/Library/Printers/LJ2405D_ARM_Test/` 加载过滤器。

## 日常打印

1. 在“预览”打开一份 PDF，按 **⌘P**，选择 **LJ2405D_ARM_Test**。
2. 选择 A4、纵向、1 份。首次使用先关闭双面，仅打印第 1 页。需要保留原尺寸时，选“缩放”并输入 **100%**。
3. 单面正常后，用两页文档试双面。竖版文档像书本一样左右翻页选**长边**，像挂历一样上下翻页选**短边**。
4. 若保留了原队列，一次只用一个队列向同一台打印机发送任务。应用打印后可运行 `lpstat -d` 检查默认打印机。

也可以从终端打印。以下命令**会实际出纸**，替换文件路径后选择需要的一条执行。

```sh
lp -d LJ2405D_ARM_Test -o media=A4 -o sides=one-sided "/路径/文档.pdf"
lp -d LJ2405D_ARM_Test -o media=A4 -o sides=two-sided-long-edge "/路径/文档.pdf"
lp -d LJ2405D_ARM_Test -o media=A4 -o sides=two-sided-short-edge "/路径/文档.pdf"
```

## 常见问题

| 现象 | 处理方法 |
|---|---|
| 构建提示未初始化 brlaser 或版本不符 | 在仓库根目录执行 `git submodule update --init third_party/brlaser`，再运行 `./build.sh` |
| 安装提示原队列不存在、设备地址不符或默认值不同 | 核对 `lpstat -p -d` 和 `lpstat -v`。原队列名称或默认值与方式 A 不符时，可选择方式 B |
| 添加队列时提示传统打印机驱动已弃用 | 在实测系统上仍可安装。按“检查安装”核对结果，后续 macOS 的兼容性需另行验证 |
| 提示过滤器失败或缺少过滤器 | 检查专用 PPD 和过滤器路径，运行 `cupstestppd /etc/cups/ppd/LJ2405D_ARM_Test.ppd`。不要将过滤器指向仓库或临时目录 |
| 任务停在队列里 | 在“打印中心”检查暂停、缺纸和连接状态。用 `lpstat -o LJ2405D_ARM_Test` 查看任务，避免重复提交 |
| 纸面倾斜或尺寸不对 | 理齐纸叠，让纸盒导板贴住纸边，核对 A4 和 100% 缩放。可按[实验说明](research/experiments.md#扩展离线验证)生成标定页 |

## 备份和回退

**安装前备份（可选）**　已有原厂驱动和 `Lenovo_LJ2405D` 队列时，可运行下列脚本。默认安装包为 `$HOME/Downloads/LenovoPrinterDrivers_4.0.3.dmg`，位置不同时将实际路径作为第一个参数传入。

```sh
./research/backup.sh
```

脚本在用户主目录创建私有备份，保存驱动、安装包、PPD、设备信息和可用的用户偏好。检查归档和 SHA-256 校验结果，妥善保管备份。仅重新运行原厂安装包能否完整恢复配置尚未验证。

**切回原打印机**　若 macOS 自动将上次使用的打印机设为默认，可在系统设置中重新选择原默认打印机。方式 A 也可执行 `python3 research/test_queue.py restore-default`。只想切回原驱动时，无需卸载。

**卸载方式 A**　先恢复联想默认队列，确认两个队列均无待处理任务，再执行以下命令。它只移除本项目的队列和专用过滤器。

```sh
python3 research/test_queue.py remove
```

**卸载方式 B**　先确认该队列和目录由本次手动安装创建，并检查 `lpstat -o LJ2405D_ARM_Test` 没有输出。删除队列会取消其未完成的作业。确认后逐步执行，遇错停止。

```sh
lpadmin -x LJ2405D_ARM_Test &&
  sudo rm /Library/Printers/LJ2405D_ARM_Test/rastertobrlaser &&
  sudo rmdir /Library/Printers/LJ2405D_ARM_Test
```

请保留原有打印机和联想目录，无需重置打印系统。

## 延伸阅读

- [对照实验与实机结果](research/experiments.md) 包含样稿生成、离线对比、原始作业测试与验证范围。
- [驱动分析与研究过程](LJ2405D-驱动分析与研究过程.md) 记录选型、协议差异和补丁依据。
- [brlaser 许可证](third_party/brlaser/COPYING) 随上游子模块提供。
