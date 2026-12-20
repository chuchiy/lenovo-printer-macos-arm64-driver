# 在 Apple Silicon Mac 上用 brlaser 驱动联想 LJ2405D

**全新安装只需一个 Bash 脚本，无需 Python、联想安装包、旧打印队列或 Rosetta。** 用 USB 直连 LJ2405D，编译并安装原生 arm64 的 [brlaser 6.2.8](https://github.com/Owl-Maintain/brlaser/tree/edf2770c4573973d5b90ce57ec407e675348c196)。安装后在“预览”等应用里选择 **LJ2405D_ARM_Test** 即可打印。

已在有联想队列的 macOS 27.0.1、CUPS 2.3 上实测 A4 普通纸、600 dpi、单面和长短边双面。**全新安装流程已做模拟测试，尚未在干净系统或 macOS 28 上实测。** [兼容性说明](#macos-28-和联想旧驱动)列出了需要验证的条件。

## 全新安装

需要 Xcode 命令行工具、Git 和 CMake，首次使用可先看[准备环境](#准备环境)。打开打印机电源，只连接一台 LJ2405D。若已有打印机，先记下默认值并等任务完成。

在“终端”里用当前登录用户**逐行执行**。前两行下载并进入项目，第三行完成编译、测试、安装和检查。已有完整仓库时，在仓库根目录只运行第三行。不要加 `sudo`。这些命令不会出纸。

```sh
git clone --recurse-submodules https://github.com/chuchiy/lenovo-printer-macos-arm64-driver.git
cd lenovo-printer-macos-arm64-driver
./build.sh --install
```

脚本先检查队列和 USB 设备，再从固定版本的源码临时编译原版 brlaser。上游 4 项测试和专用 PPD 检查通过后，macOS 会弹出管理员验证窗口。授权后脚本安装 arm64 过滤器，添加不共享的队列，并核对安装结果。看到 `Installed and verified LJ2405D_ARM_Test (stock).` 即可进入[日常打印](#日常打印)。

如果已有 `LJ2405D_ARM_Test`，请直接运行 `./build.sh --check`，无需重复安装。遇到错误请先停下，查看[常见问题](#常见问题)。

无需先在“系统设置”中添加打印机，也无需手填设备地址。脚本不会主动指定默认打印机。原来没有任何队列时，系统可能将第一台打印机设为默认。已有联想默认队列且希望沿用它的地址时，可用[已有队列安装](#已有队列安装)。

<details>
<summary>查看编译、安装和检查实际调用的命令（无需手动执行）</summary>

正常安装时，**写入系统的只有 3 条命令**。用 `mkdir` 建目录，`install` 放入过滤器，`lpadmin` 添加队列。其他工具负责查询、校验和请求授权。

下表按调用顺序列出 [build.sh](build.sh) 的主要命令，重复检查合并列出。`<USB地址>` 代表完整设备地址，可能包含序列号，请勿公开。`<临时PPD>` 是脚本从上游 PPD 生成的专用文件，仅在安装期间存在。`<原版过滤器>` 指本次临时构建的 `stock/rastertobrlaser`，脚本退出时会清理临时目录。

| 脚本内部命令 | 用途 |
|---|---|
| `lpstat -l -e` | 列出可用队列。安装前和添加队列前均检查同名冲突 |
| `lpstat -o <已有队列名>` | 仅对已有的 LJ2405D USB 队列检查未完成任务 |
| `lpinfo -v` | 只接受唯一一条型号完全匹配的 `direct usb://Lenovo/LJ2405D`，保留查询参数 |
| `lpstat -d` | 已有队列时，比较安装前后的默认值 |
| `git -C <子模块目录> archive <固定提交> \| tar -xf - -C <临时源码目录>` | 导出固定版本源码，不使用子模块工作区里的改动 |
| `cmake -S . -B build -DCMAKE_OSX_ARCHITECTURES=arm64` | 在临时源码目录配置 arm64 构建 |
| `cmake --build build -j4` | 编译原版过滤器、测试程序并生成上游 PPD |
| `ctest --test-dir build --output-on-failure` | 执行 4 项上游测试，失败则停止 |
| `lipo -verify_arch arm64 <原版过滤器>` | 核对架构 |
| `codesign --verify --strict <原版过滤器>` | 核对签名 |
| `awk` | 写入专用过滤器路径和机型，只保留 A4、600 dpi，保留原版双面设置 |
| `cupstestppd -I filters <临时PPD>` | 安装前检查 PPD 结构，暂时跳过过滤器路径 |
| `/usr/bin/osascript -e 'on run argv' -e 'do shell script (item 1 of argv) with administrator privileges' -e 'end run' '<文件命令>'` | 弹出系统管理员验证窗口。脚本将下面两行用 `&&` 连接后作为一个参数传入 |
| `/bin/mkdir -m 755 /Library/Printers/LJ2405D_ARM_Test` | 创建专用目录 |
| `/usr/bin/install -o root -g wheel -m 755 <原版过滤器> /Library/Printers/LJ2405D_ARM_Test/rastertobrlaser` | 安装过滤器。随后用 `stat` 检查权限，`cmp` 比较文件内容，并复核架构和签名 |
| `cupstestppd <临时PPD>` | 检查 PPD 和已安装的过滤器路径 |
| `lpadmin -p LJ2405D_ARM_Test -D LJ2405D_ARM_Test -v <USB地址> -P <临时PPD> -o printer-is-shared=false -E` | 添加并启用队列，关闭共享 |
| `lpstat -v LJ2405D_ARM_Test` | 核对队列使用的 USB 地址与发现结果一致 |
| `cupstestppd /etc/cups/ppd/LJ2405D_ARM_Test.ppd` | 检查 CUPS 实际保存的 PPD |

单独运行 `./build.sh --check` 只读。脚本用 `stat` 和 `grep` 检查安装目录、所有者、权限、机型和过滤器路径，并调用以下命令。核对的是队列保存的地址，无需重新发现设备。

```sh
lipo -verify_arch arm64 /Library/Printers/LJ2405D_ARM_Test/rastertobrlaser
codesign --verify --strict /Library/Printers/LJ2405D_ARM_Test/rastertobrlaser
lpstat -v LJ2405D_ARM_Test
cupstestppd /etc/cups/ppd/LJ2405D_ARM_Test.ppd
```

若安装过滤器后添加队列失败且没有同名队列或 PPD，脚本会核验专用目录并尝试用 `/bin/rm` 和 `/bin/rmdir` 清理刚安装的文件和空目录。若队列已经出现，先按[检查安装](#检查安装)核对，再决定是否[卸载](#备份和回退)。

</details>

## macOS 28 和联想旧驱动

本项目检查的联想 PPD 版本为 4.0.6。负责转换页面的 `rastertobrother2300` 只有 Intel 版本。根据 [Apple 的 Rosetta 说明](https://support.apple.com/zh-cn/102527)和 [macOS 27 发布说明](https://developer.apple.com/documentation/macos-release-notes/macos-27-release-notes#Rosetta)，macOS 28 只为部分旧游戏保留相应支持。**旧安装包能否完成安装仍未验证。即使文件装上，这版 Intel 过滤器也无法再靠 Rosetta 打印。** 已经装过旧驱动的 Mac 同样受影响。

本项目由 macOS 的 CUPS 发现 USB 设备，系统将 PDF 转成光栅，原生 brlaser 过滤器生成打印数据，系统 USB 后端负责发送。专用 PPD 描述打印选项和过滤器路径。整个流程无需运行联想程序。

在 macOS 28 上需要分别验证构建工具、USB 发现、传统 PPD 队列创建和过滤器加载。若系统不再支持这类队列，可另行验证让 Linux 打印服务器运行 brlaser、USB 连接打印机，再通过 IPP 共享给 Mac。此备选方案尚未实测。

## 准备环境

逐行查看工具是否可用。`uname -m` 应显示 `arm64`。若显示 `x86_64`，请换用原生终端。

```sh
uname -m
xcode-select -p
git --version
cmake --version
command -v cups-config ppdc cupstestppd lpadmin lpstat lpinfo
```

- 缺 Xcode 命令行工具时，运行 `xcode-select --install`，按提示完成安装。
- 已安装 [Homebrew](https://brew.sh/) 时，可用 `brew install cmake` 安装 CMake。
- 最后一行应列出六个 CUPS 工具的路径。缺失时先检查系统环境。离线对比还需要 `cupsfilter`。

## 一键构建

**只想编译或做离线验证时**，在仓库根目录逐行执行。首次检出没有子模块时需要第一行，已完整克隆时可以跳过。直接下载 ZIP 会缺少子模块源码。

```sh
git submodule update --init third_party/brlaser
./build.sh
./build.sh --stage
```

不带参数的 `./build.sh` 会把原版和实验版保存在 `build/` 下，`--stage` 生成并检查 `build/LJ2405D_ARM_Test-stock.ppd`。请勿直接安装上游的 `build/stock/brl2300d.ppd`，其中仍是上游过滤器路径。日常安装只运行 `./build.sh --install`，它会独立编译原版，不用提前构建，也不应用实验版的 24 像素补偿。

## 已有队列安装

如果原队列名为 `Lenovo_LJ2405D`、对应 USB 直连的 LJ2405D 且仍为默认，可以沿用该队列的设备地址。按需[备份](#备份和回退)后，等原队列空闲，再用以下命令替代全新安装的第三行。脚本会自动编译，核对两个队列的 USB 地址和原默认值。两种安装方式只选一种。

```sh
./build.sh --install --from-lenovo
```

## 检查安装

安装时自动检查，也可单独运行以下命令复查。第一行检查安装文件和队列，无需重新编译。后两行显示队列状态、默认打印机和打印选项。检查不会出纸，无法确认实际打印方向或纸面质量。

```sh
./build.sh --check
lpstat -p LJ2405D_ARM_Test -d
lpoptions -p LJ2405D_ARM_Test -l | grep -E '^(PageSize|Resolution|Duplex)/'
```

确认队列已启用、纸型为 A4、分辨率为 600 dpi，并能看到双面选项。安装后无需保留终端窗口。

## 日常打印

1. 在“预览”打开一份 PDF，按 **⌘P**，选择 **LJ2405D_ARM_Test**。
2. 选择 A4、纵向、1 份。首次使用先关闭双面，仅打印第 1 页。需要保留原尺寸时，选“缩放”并输入 **100%**。
3. 单面正常后，用两页文档试双面。竖版文档像书本一样左右翻页选**长边**，像挂历一样上下翻页选**短边**。
4. 若保留了原队列，一次只用一个队列向同一台打印机发送任务。应用打印后运行 `lpstat -d` 核对默认打印机。

也可以从终端打印。以下命令**会实际出纸**，替换文件路径后选择需要的一条执行。

```sh
lp -d LJ2405D_ARM_Test -o media=A4 -o sides=one-sided "/路径/文档.pdf"
lp -d LJ2405D_ARM_Test -o media=A4 -o sides=two-sided-long-edge "/路径/文档.pdf"
lp -d LJ2405D_ARM_Test -o media=A4 -o sides=two-sided-short-edge "/路径/文档.pdf"
```

## 常见问题

| 现象 | 处理方法 |
|---|---|
| 构建提示未初始化 brlaser 或版本不符 | 按[一键构建](#一键构建)重新初始化子模块并构建 |
| 找不到 USB 设备或发现多台同型号设备 | 检查电源和 USB 连接，只保留一台 LJ2405D，再运行 `./build.sh --discover`。仍找不到时在本机查看 `lpinfo -v`，不要猜地址或公开序列号 |
| 提示原队列不存在或默认值不同 | 使用全新安装命令 `./build.sh --install`，无需创建联想队列或修改默认值 |
| 队列名或目录已占用 | 先核对是否为本项目安装。不要覆盖、手动删除或重置打印系统 |
| 添加队列时提示传统打印机驱动已弃用 | 实测系统上仍能安装。若系统拒绝添加队列，停止并检查 CUPS 兼容性 |
| 提示过滤器失败或缺少过滤器 | 运行 `./build.sh --check` 核对专用 PPD 和过滤器。不要将过滤器指向仓库或临时目录 |
| 任务停在队列里 | 在“打印中心”检查暂停、缺纸和连接状态。用 `lpstat -o LJ2405D_ARM_Test` 查看任务，避免重复提交 |
| 纸面倾斜或尺寸不对 | 理齐纸叠，让纸盒导板贴住纸边，核对 A4 和 100% 缩放。可按[实验说明](research/experiments.md#扩展离线验证)生成标定页 |

## 备份和回退

**全新安装的卸载方法**　如有其他默认打印机，先在系统设置中恢复原默认值。等队列空闲后，在仓库根目录执行下面一行。无需连接打印机，也无需联想队列。

```sh
./build.sh --remove
```

脚本检查队列归属、未完成任务和专用文件。卸载只移除 `LJ2405D_ARM_Test` 和专用过滤器。没有旧队列时，卸载后不会自动获得其他可用驱动。

**已有联想默认队列的回退方法**　若应用打印后默认值从 `Lenovo_LJ2405D` 变为测试队列，可执行第一行恢复。只想切回原队列就到此为止。需要卸载时，确认两个队列空闲后再执行第二行。

```sh
./build.sh --restore-default
./build.sh --remove --from-lenovo
```

**安装前备份（可选）**　已有原厂驱动和 `Lenovo_LJ2405D` 队列时，可运行下列脚本。默认安装包为 `$HOME/Downloads/LenovoPrinterDrivers_4.0.3.dmg`，位置不同时将实际路径作为第一个参数传入。

```sh
./research/backup.sh
```

脚本在用户主目录创建私有备份，保存驱动、安装包、PPD、设备信息和可用的用户偏好。检查归档和 SHA-256 校验结果，妥善保管备份。仅重新运行原厂安装包能否完整恢复配置尚未验证。

## 延伸阅读

- [对照实验与实机结果](research/experiments.md) 包含样稿生成、离线对比、原始作业测试与验证范围。
- [驱动分析与研究过程](LJ2405D-驱动分析与研究过程.md) 记录选型、协议差异和补丁依据。
- [brlaser 许可证](third_party/brlaser/COPYING) 随上游子模块提供。
