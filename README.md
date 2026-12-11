# MOSS Long-Audio Chunking & Collaborative Diarization Client

A lightweight Windows desktop client designed for `MOSS-Transcribe-Diarize` servers running on **8GB VRAM GPUs (e.g., RTX 2070 / 3060 / 4060)**. It prevents CUDA Out-Of-Memory (OOM) errors and token truncation on long recordings by splitting media locally via FFmpeg, batch-queuing chunks to the server, syncing speaker aliases edited in the WebUI, and merging shifted timestamps into unified `.srt` and `.txt` transcripts.

This project does not modify, quantize, or fine-tune the model. It helps run long recordings with limited VRAM by splitting them into smaller jobs and queueing them for a MOSS server; actual VRAM requirements depend on the server and model settings.

The source tree excludes FFmpeg binaries and the MSI installer. The application source and documentation are MIT-licensed; FFmpeg and its dependencies are third-party software with separate licenses (see `Runtime/LICENSE`).

![MOSS client English interface](docs/images/moss-client-en.png)

---

## Key Features

* **FFmpeg Audio Slicing**: Extracts and splits audio/video files (`.mp4`, `.mkv`, `.m4a`, `.mp3`, `.wav`, etc.) into 16kHz mono PCM WAV chunks.
* **Auto Endpoint Discovery & Persistence**: Queries `/openapi.json` to detect job submission routes (`/api/jobs`) and persists all settings in a local `config.json`.
* **Three-Stage Collaborative Workflow**:
  1. **Batch Queue Upload**: Uploads time-indexed chunks (e.g., `01_recording_00m00s.wav`) to the server queue in seconds.
  2. **WebUI Proofreading**: Edit transcription text and per-chunk speaker labels (`S01`, `S02`) directly in the MOSS WebUI to prevent speaker ID collisions across chunks.
  3. **Merged Export**: Pulls proofread segments and speaker mappings, strips inline `[0.01][S01]` tags, offsets timestamps accurately, and exports merged `.srt` and `.txt` files.

---

## Model & FFmpeg Downloads

* **MOSS-Transcribe-Diarize**: [Project and server code](https://github.com/OpenMOSS/MOSS-Transcribe-Diarize) · [Model weights](https://huggingface.co/OpenMOSS-Team/MOSS-Transcribe-Diarize)
* **FFmpeg / FFprobe**: [Official download page](https://ffmpeg.org/download.html) · [Windows builds](https://www.gyan.dev/ffmpeg/builds/)

---

## Quick Start

### 1. Server LAN & Firewall Setup (One-Time)
1. Copy `enable_lan_server.bat` into the root folder of `MOSS-Transcribe-Diarize-Windows-Portable` on the server machine.
2. Right-click `enable_lan_server.bat` and select **Run as administrator**. It configures `start_portable.py` to listen on `0.0.0.0:7860`, opens **TCP port 7860** in Windows Defender Firewall, and displays the server's LAN IPv4 address.
3. Launch `启动MOSS字幕工具.bat` on the server.

### 2. Install or Run the Client
For the prebuilt Windows x64 installer, see [Release v0.1](https://github.com/catyeto/MossClinetForLowVram/releases/tag/v0.1). The installer does not bundle FFmpeg; set the path to your separately downloaded `ffmpeg.exe` after installation.

1. Install the Python dependencies with `pip install requests`.
2. Obtain FFmpeg separately, then set the `ffmpeg.exe` path in the client.
3. Run `python moss_gui_client.py` and enter the server LAN IP and port (`7860`).

### 3. Transcribe & Export
1. Select your target audio or video file.
2. Click **① 切分并全部上传到服务器队列 (Split & Batch Upload)** to queue all segments.
3. Click **打开 WebUI 校对页面 (Open WebUI)** to proofread text and assign real speaker names per segment.
4. Click **③ 从服务器拉取全部校对结果并合并导出 (Pull & Export Merged Subtitles)** to save the final `.srt` and `.txt` outputs.

---

## Configuration (`config.json`)

Stored in the application root directory and updated automatically on save or run:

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

## Star History

[![Star History Chart](https://api.star-history.com/svg?repos=catyeto/MossClinetForLowVram&type=Date)](https://star-history.com/#catyeto/MossClinetForLowVram&Date)