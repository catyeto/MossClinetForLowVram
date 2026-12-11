# 项目构建与环境依赖说明 (Build & Dependencies Guide)

本文档详细列出了编译、打包 **MOSS 长音频切片转录与协同校对工作站**（生成独立可执行文件 `.exe` 及 Windows 安装包 `.msi`）所需的全部软硬件环境、Python 依赖库、外部二进制工具及构建工具链。

---

## 一、 系统与基础运行时环境

| 依赖项 | 最低 / 推荐版本 | 用途说明 | 获取与安装方式 |
| :--- | :--- | :--- | :--- |
| **操作系统** | Windows 10 / Windows 11 (x64) | 目标构建与运行平台 | 仅支持 64 位 Windows 架构 |
| **Python** | Python 3.10 ~ 3.14 (推荐 3.12+) | 运行源码及执行 PyInstaller 打包 | [Python 官网](https://www.python.org/)（安装时勾选 `Add Python to PATH` 和 `tcl/tk`） |
| **.NET SDK** | .NET 8.0 SDK (x64) | 运行 WiX Toolset CLI 生成 `.msi` 安装包 | 执行官方直装脚本或访问 [.NET 下载页](https://dotnet.microsoft.com/download/dotnet/8.0) |
| **PowerShell** | PowerShell 5.1 或 PowerShell 7+ | 执行自动化构建脚本 `build_msi.ps1` | Windows 系统内置 |

---

## 二、 Python 第三方依赖库

本项目遵循极简依赖原则，GUI 界面与本地文件处理均基于 Python 标准库（`tkinter`、`json`、`subprocess`、`threading`、`pathlib`、`re`），仅需安装以下 2 个第三方包：

```bash
pip install --upgrade requests pyinstaller
```

* **`requests` (`>=2.31.0`)**：用于客户端与 `MOSS-Transcribe-Diarize` 服务端进行 HTTP 通信（接口自动探测 `/openapi.json`、批量上传音频切片 `POST /api/jobs`、轮询任务状态及拉取字幕分段）。
* **`pyinstaller` (`>=6.0.0`)**：用于将 Python 解释器、标准库及 `moss_gui_client.py` 打包为独立运行的 Windows 桌面应用程序（`dist/MossAudioClient/MossAudioClient.exe`）。

---

## 三、 外部二进制与本地资源依赖

MSI 安装包不会捆绑 FFmpeg。客户端的音视频切片和时长探测功能需要外部的 FFmpeg 与 FFprobe；用户需自行下载，并在客户端中设置 `ffmpeg.exe` 路径（`ffprobe.exe` 放在同一目录或加入 PATH）。

### 1. FFmpeg 音视频处理引擎（运行时需要，不随 MSI 分发）
* **用途说明**：读取音视频时长，并将长音频切分为 16kHz 单声道 WAV 片段。
* **获取来源**：[FFmpeg 官方下载页](https://ffmpeg.org/download.html)；Windows 构建可从 [Gyan.dev FFmpeg Builds](https://www.gyan.dev/ffmpeg/builds/) 获取。
* **许可说明**：FFmpeg 构建及其依赖有各自的许可要求。请在自行下载或分发二进制时遵守对应条款。

### 2. 多语言包资源（自动生成 / 可扩展）
* **存放路径**：
  * `locales/zh.json`（简体中文）
  * `locales/en.json`（English）
* **用途说明**：界面多语言国际化字典。首次运行 `moss_gui_client.py` 或执行 `build_msi.ps1` 时会自动生成；如需扩展其他语言（如 `ja.json`），直接放入此目录即可被安装包自动收录。

---

## 四、 MSI 安装包构建工具链 (WiX Toolset)

用于将 PyInstaller 产物封装为支持**自定义选择安装路径**、自动创建桌面及开始菜单快捷方式的原生 Windows `.msi` 安装包：

1. **配置 NuGet 包源**（若新装 .NET SDK 未配置默认源）：
   ```powershell
   dotnet nuget add source https://api.nuget.org/v3/index.json -n nuget.org
   ```
2. **安装 WiX Toolset CLI（锁定 `5.0.2` 稳定版，避免 v7 协议交互拦截）**：
   ```powershell
   dotnet tool install --global wix --version 5.0.2 --add-source https://api.nuget.org/v3/index.json
   ```
3. **WiX UI 扩展组件 (`WixToolset.UI.wixext` `5.0.2`)**：
   * 提供 `WixUI_InstallDir` 标准图形化安装向导（支持用户自主选择安装目录）。
   * 构建脚本 `build_msi.ps1` 会自动从 NuGet CDN 直链下载并解压至本地 `.wix_ext/` 目录调用，无需额外手动配置。

---

## 五、 完整构建目录检查清单

执行打包前，请核对项目文件夹结构是否完整：

```text
MossClinetForLowVram/
├── moss_gui_client.py          # 客户端主程序源码
├── Product.wxs                 # WiX v5 MSI 安装包结构定义文件
├── build_msi.ps1               # 一键自动化构建 PowerShell 脚本
└── locales/                    # [自动生成] 界面多语言资源目录
    ├── zh.json
    └── en.json
```

---

## 六、 一键执行打包与常见故障排查

### 执行打包命令
在项目根目录打开 PowerShell，运行：
```powershell
powershell -ExecutionPolicy Bypass -File .\build_msi.ps1
```
构建成功后，将在当前目录生成 **`MOSS-Audio-Client-Setup.msi`**。

### 常见环境问题速查
* **`No .NET SDKs were found`**：本机仅安装了 .NET 运行时，请运行官方安装脚本补装 .NET 8 SDK：
  ```powershell
  Invoke-WebRequest -Uri "https://dot.net/v1/dotnet-install.ps1" -OutFile "$env:TEMP\dotnet-install.ps1"
  powershell -ExecutionPolicy Bypass -File "$env:TEMP\dotnet-install.ps1" -Channel 8.0 -InstallDir "$env:ProgramFiles\dotnet"
  ```
* **`No NuGet sources are defined or enabled`**：执行 `dotnet nuget add source https://api.nuget.org/v3/index.json -n nuget.org` 注册官方源即可。
* **切片或时长探测时找不到 FFmpeg**：单独下载 FFmpeg/FFprobe，在客户端设置 `ffmpeg.exe` 路径，并确保 `ffprobe.exe` 位于同一目录或 PATH 中。