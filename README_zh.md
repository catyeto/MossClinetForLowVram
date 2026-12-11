# MOSS 长音频自动切片转录与协同校对客户端

专为 **8GB 显存显卡（如 RTX 2070 / 3060 / 4060）** 部署的 `MOSS-Transcribe-Diarize` 服务端设计的 Windows 桌面客户端。解决长会议录音直接推理易触发 OOM（显存溢出）或 Token 截断的问题，实现本地无损切片、批量队列推送、WebUI 校对联动以及跨分段说话人映射合并导出。

本项目不修改、量化或微调模型，而是通过长音频切片和任务排队，降低每次提交给 MOSS 服务端的处理负荷，帮助显存有限的设备使用该模型；实际显存需求取决于服务端和模型配置。

源码仓库不包含 FFmpeg 可执行文件或 MSI 安装包。应用源码和文档采用 MIT 许可证；FFmpeg 及其依赖为单独许可的第三方软件，详见 `Runtime/LICENSE`。

![MOSS 客户端中文界面](docs/images/moss-client-zh.png)

---

## 核心功能

* **FFmpeg 音视频切片**：自动将长视频/音频（MP4/MKV/M4A/MP3/WAV 等）按设定时长（默认 300 秒）转换为 16kHz 单声道 WAV 切片。
* **自动接口探测与配置持久化**：自动拉取服务端 `/openapi.json` 识别异步任务路由（`/api/jobs`），所有参数及探测结果自动保存至安装目录的 `config.json`。
* **三段式协同校对工作流**：
  1. **批量推送排队**：切片带顺序编号与时间前缀（如 `01_会议录音_00m00s.wav`）一次性推入服务端推理队列。
  2. **WebUI 人工校对**：在浏览器打开 MOSS WebUI 逐段修改错别字与每段独立出现的说话人标签（解决不同切片中 `S01` 对应不同人物的串号问题）。
  3. **一键时间轴重排与合并导出**：自动读取 WebUI 保存的人物映射表，清洗内嵌浮点时间戳 `[0.01][S01]`，累加切片偏移秒数，合并导出完整的 `.srt` 字幕与带时间戳的 `.txt` 文稿。

---

## 模型与 FFmpeg 下载

* **MOSS-Transcribe-Diarize**：[项目与服务端代码](https://github.com/OpenMOSS/MOSS-Transcribe-Diarize) · [模型权重下载](https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize)
* **FFmpeg / FFprobe**：[FFmpeg 官方下载页](https://ffmpeg.org/download.html) · [Windows 版本](https://www.gyan.dev/ffmpeg/builds/)

---

## 快速使用指南

### 第一步：配置服务端（仅需执行一次）
1. 将 `enable_lan_server.bat` 复制到服务端 `MOSS-Transcribe-Diarize-Windows-Portable` 根目录。
2. **右键以管理员身份运行** `enable_lan_server.bat`，脚本会自动将监听地址改为 `0.0.0.0` 并放行防火墙 **TCP 7860** 端口，同时显示服务端局域网 IP。
3. 启动服务端的 `启动MOSS字幕工具.bat`。

### 第二步：安装或从源码运行客户端
Windows x64 预编译安装包见 [v0.1 Release](https://github.com/catyeto/MossClinetForLowVram/releases/tag/v0.1)。安装包不包含 FFmpeg；安装后请下载 FFmpeg 并在客户端中指定 `ffmpeg.exe` 路径。

1. 安装 Python 依赖：`pip install requests`。
2. 单独获取 FFmpeg，并在客户端中设置 `ffmpeg.exe` 路径。
3. 运行 `python moss_gui_client.py`，输入服务端局域网 IP（本机部署可填 `127.0.0.1`）与端口 `7860`，点击 **探测接口** 确认连通。

### 第三步：转录与导出
1. 点击 **选择音视频...** 导入长录音或录像文件。
2. 点击 **① 切分并全部上传到服务器队列**，等待所有切片推送完毕。
3. 点击 **打开 WebUI 校对页面**，待服务端推理完成后在网页端修改人物姓名与错字并保存。
4. 返回客户端点击 **③ 从服务器拉取全部校对结果并合并导出**，选择保存位置即可同时生成 `.srt` 和 `.txt` 文件。

---

## 本地配置文件说明 (`config.json`)

程序首次运行会在同级目录生成 `config.json`，可直接修改或通过界面同步：

```json
{
  "server_ip": "127.0.0.1",
  "server_port": "7860",
  "api_endpoint": "/api/jobs",
  "upload_field": "file",
  "chunk_seconds": "300",
  "ffmpeg_path": "C:\\Program Files\\MOSS-Audio-Client\\runtime\\bin\\ffmpeg.exe"
}
```

---

## Star 历史

[![Star 历史趋势图](https://api.star-history.com/svg?repos=catyeto/MossClinetForLowVram&type=Date)](https://star-history.com/#catyeto/MossClinetForLowVram&Date)