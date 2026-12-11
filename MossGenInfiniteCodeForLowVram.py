import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

try:
    import requests
except ImportError:
    raise SystemExit("缺少 requests 库，请先运行: pip install requests")


# ==================== 全局默认配置区 ====================
BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"
LOCAL_FFMPEG = BASE_DIR / "runtime" / "bin" / "ffmpeg.exe"

DEFAULT_CONFIG = {
    "server_ip": "127.0.0.1",
    "server_port": "7860",
    "api_endpoint": "/api/transcribe",
    "upload_field": "file",
    "chunk_seconds": "300",
    "ffmpeg_path": str(LOCAL_FFMPEG) if LOCAL_FFMPEG.is_file() else "ffmpeg",
    "discovered_endpoints": ["/api/transcribe"],
}
# ========================================================


class MossClientGUI:
    SPEAKER_LINE_RE = re.compile(
        r"^(?:\[|【)?(S\d+|SPEAKER[_\s]?\d+|Speaker[_\s]?\d+|说话人\s*\d+)(?:\]|】|:|：)\s*(.*)$",
        re.IGNORECASE,
    )

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("MOSS 长音频切片转录与跨段人物命名工具 (8GB显存优化版)")
        self.root.geometry("1000x770")
        self.root.minsize(900, 680)

        # 加载本地 config.json
        self.config = self.load_config()
        self.endpoint_field_map: dict[str, str] = {}  # {endpoint_path: detected_file_field}

        # 状态数据
        self.is_running = False
        self.chunk_results = []
        self.speaker_vars = {}

        self._build_ui()

    # ================= 本地 config.json 读写 =================
    def load_config(self) -> dict:
        cfg = DEFAULT_CONFIG.copy()
        if CONFIG_FILE.is_file():
            try:
                saved = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                if isinstance(saved, dict):
                    cfg.update(saved)
            except Exception:
                pass
        else:
            # 首次启动自动落盘一份默认 config.json
            try:
                CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
        return cfg

    def save_config(self, silent: bool = False):
        endpoints = list(self.endpoint_combo["values"]) if hasattr(self, "endpoint_combo") else self.config.get("discovered_endpoints", [])
        cur_ep = self.endpoint_var.get().strip()
        if cur_ep and cur_ep not in endpoints:
            endpoints.insert(0, cur_ep)

        self.config = {
            "server_ip": self.ip_var.get().strip(),
            "server_port": self.port_var.get().strip(),
            "api_endpoint": cur_ep,
            "upload_field": self.field_var.get().strip() or "file",
            "chunk_seconds": self.chunk_sec_var.get().strip(),
            "ffmpeg_path": self.ffmpeg_var.get().strip(),
            "discovered_endpoints": endpoints,
        }
        try:
            CONFIG_FILE.write_text(json.dumps(self.config, ensure_ascii=False, indent=2), encoding="utf-8")
            if not silent:
                self.log(f"配置已保存到本地: {CONFIG_FILE}")
        except Exception as e:
            self.log(f"保存 config.json 失败: {e}")

    # ================= 界面构建 =================
    def _build_ui(self):
        cfg_frame = ttk.LabelFrame(self.root, text="1. 服务与切片参数配置 (自动同步至 config.json)", padding=10)
        cfg_frame.pack(fill="x", padx=10, pady=6)

        # 第一行：IP、端口、路由下拉框、字段名、探测按钮
        row1 = ttk.Frame(cfg_frame)
        row1.pack(fill="x", pady=3)

        ttk.Label(row1, text="服务器 IP:").pack(side="left")
        self.ip_var = tk.StringVar(value=self.config["server_ip"])
        ttk.Entry(row1, textvariable=self.ip_var, width=15).pack(side="left", padx=(4, 10))

        ttk.Label(row1, text="端口:").pack(side="left")
        self.port_var = tk.StringVar(value=self.config["server_port"])
        ttk.Entry(row1, textvariable=self.port_var, width=6).pack(side="left", padx=(4, 10))

        ttk.Label(row1, text="API 路径:").pack(side="left")
        self.endpoint_var = tk.StringVar(value=self.config["api_endpoint"])
        self.endpoint_combo = ttk.Combobox(
            row1,
            textvariable=self.endpoint_var,
            values=self.config.get("discovered_endpoints", [self.config["api_endpoint"]]),
            width=22,
        )
        self.endpoint_combo.pack(side="left", padx=(4, 10))
        self.endpoint_combo.bind("<<ComboboxSelected>>", self._on_endpoint_selected)

        ttk.Label(row1, text="上传字段:").pack(side="left")
        self.field_var = tk.StringVar(value=self.config["upload_field"])
        ttk.Entry(row1, textvariable=self.field_var, width=9).pack(side="left", padx=(4, 10))

        ttk.Button(row1, text="探测接口并刷新列表", command=self.discover_server_endpoints).pack(side="left", padx=3)
        ttk.Button(row1, text="保存配置", command=lambda: self.save_config(silent=False)).pack(side="left", padx=3)

        # 第二行：切片时长、FFmpeg路径
        row2 = ttk.Frame(cfg_frame)
        row2.pack(fill="x", pady=3)

        ttk.Label(row2, text="单段时长(秒):").pack(side="left")
        self.chunk_sec_var = tk.StringVar(value=self.config["chunk_seconds"])
        ttk.Entry(row2, textvariable=self.chunk_sec_var, width=8).pack(side="left", padx=(4, 4))
        ttk.Label(row2, text="(2070 8G建议120-300s)", foreground="gray").pack(side="left", padx=(0, 15))

        ttk.Label(row2, text="FFmpeg路径:").pack(side="left")
        self.ffmpeg_var = tk.StringVar(value=self.config["ffmpeg_path"])
        ttk.Entry(row2, textvariable=self.ffmpeg_var, width=42).pack(side="left", padx=(4, 4), fill="x", expand=True)
        ttk.Button(row2, text="浏览...", command=self.browse_ffmpeg).pack(side="left")

        # 2. 文件选择与任务控制区
        file_frame = ttk.LabelFrame(self.root, text="2. 音视频文件与执行控制", padding=10)
        file_frame.pack(fill="x", padx=10, pady=6)

        frow1 = ttk.Frame(file_frame)
        frow1.pack(fill="x", pady=3)

        ttk.Label(frow1, text="目标文件:").pack(side="left")
        self.file_path_var = tk.StringVar()
        ttk.Entry(frow1, textvariable=self.file_path_var, width=68).pack(side="left", padx=(4, 6), fill="x", expand=True)
        ttk.Button(frow1, text="选择音视频...", command=self.browse_audio).pack(side="left")

        frow2 = ttk.Frame(file_frame)
        frow2.pack(fill="x", pady=(6, 0))

        self.start_btn = ttk.Button(frow2, text="▶ 开始自动切分并批量转录", command=self.start_pipeline)
        self.start_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = ttk.Button(frow2, text="■ 停止任务", command=self.stop_pipeline, state="disabled")
        self.stop_btn.pack(side="left", padx=(0, 15))

        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(frow2, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.status_label = ttk.Label(frow2, text="就绪", width=18, anchor="e")
        self.status_label.pack(side="right")

        # 3. 中部选项卡
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=10, pady=6)

        log_tab = ttk.Frame(self.notebook)
        self.notebook.add(log_tab, text="运行日志与接口探测输出")
        self.log_text = scrolledtext.ScrolledText(log_tab, height=14, state="disabled", font=("Consolas", 9))
        self.log_text.pack(fill="both", expand=True, padx=4, pady=4)

        speaker_tab = ttk.Frame(self.notebook)
        self.notebook.add(speaker_tab, text="★ 分段人物独立命名与导出 (转录后在此映射)")

        top_tip = ttk.Frame(speaker_tab, padding=6)
        top_tip.pack(fill="x")
        ttk.Label(
            top_tip,
            text="提示：不同切片的相同编号（如第1段S01与第2段S01）可能对应不同人物，请根据右侧首句台词参考分别填写对应人名（留空则保留原编号）：",
            foreground="#0055aa",
        ).pack(side="left")

        canvas_container = ttk.Frame(speaker_tab)
        canvas_container.pack(fill="both", expand=True, padx=6, pady=2)

        self.canvas = tk.Canvas(canvas_container, borderwidth=0, highlightthickness=0)
        scrollbar = ttk.Scrollbar(canvas_container, orient="vertical", command=self.canvas.yview)
        self.speaker_list_frame = ttk.Frame(self.canvas)

        self.speaker_list_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        self.canvas.create_window((0, 0), window=self.speaker_list_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        export_bar = ttk.Frame(speaker_tab, padding=8)
        export_bar.pack(fill="x")
        ttk.Button(export_bar, text="合并时间轴并导出最终 SRT + TXT 字幕", command=self.export_final_subtitles).pack(side="right", padx=4)
        ttk.Button(export_bar, text="从缓存目录重新加载上次分段结果", command=self.load_cached_chunks).pack(side="left", padx=4)

    # ================= 辅助交互与自动探测接口 =================
    def log(self, msg: str):
        def _append():
            self.log_text.configure(state="normal")
            timestamp = time.strftime("%H:%M:%S")
            self.log_text.insert("end", f"[{timestamp}] {msg}\n")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        self.root.after(0, _append)

    def set_status(self, text: str, progress: float | None = None):
        def _update():
            self.status_label.config(text=text)
            if progress is not None:
                self.progress_var.set(progress)
        self.root.after(0, _update)

    def browse_ffmpeg(self):
        path = filedialog.askopenfilename(title="选择 ffmpeg.exe", filetypes=[("Executable", "*.exe"), ("All Files", "*.*")])
        if path:
            self.ffmpeg_var.set(path)
            self.save_config(silent=True)

    def browse_audio(self):
        path = filedialog.askopenfilename(
            title="选择音频或视频文件",
            filetypes=[("音视频文件", "*.mp3 *.wav *.m4a *.flac *.ogg *.mp4 *.mkv *.mov *.avi"), ("所有文件", "*.*")]
        )
        if path:
            self.file_path_var.set(path)

    def get_base_url(self) -> str:
        ip = self.ip_var.get().strip()
        port = self.port_var.get().strip()
        return f"http://{ip}:{port}"

    def _on_endpoint_selected(self, _event=None):
        ep = self.endpoint_var.get().strip()
        if ep in self.endpoint_field_map:
            self.field_var.set(self.endpoint_field_map[ep])
            self.log(f"已切换接口至 {ep}，自动匹配上传字段名: {self.endpoint_field_map[ep]}")

    def discover_server_endpoints(self):
        """连接服务端并自动解析 /openapi.json 列出所有路由与上传字段名"""
        base_url = self.get_base_url()
        self.log(f"正在连接 {base_url} 并拉取 /openapi.json 接口清单...")

        def _worker():
            try:
                rt = requests.get(f"{base_url}/api/runtime", timeout=5)
                if rt.status_code == 200:
                    self.log("服务状态正常 (/api/runtime 200 OK)。")

                spec_resp = requests.get(f"{base_url}/openapi.json", timeout=8)
                spec_resp.raise_for_status()
                spec = spec_resp.json()

                paths = spec.get("paths", {})
                schemas = spec.get("components", {}).get("schemas", {})
                all_routes = []
                upload_candidates = []
                field_map = {}

                self.log(f"共发现 {len(paths)} 个服务端接口路径：")
                for route, methods in paths.items():
                    for method, detail in methods.items():
                        m_upper = method.upper()
                        summary = detail.get("summary", "")
                        self.log(f"  - [{m_upper}] {route}  {summary}")
                        if m_upper == "POST":
                            all_routes.append(route)
                            # 解析 multipart/form-data 上传字段名
                            req_body = detail.get("requestBody", {}).get("content", {})
                            form_schema = req_body.get("multipart/form-data", {}).get("schema", {})
                            if "$ref" in form_schema:
                                ref_name = form_schema["$ref"].split("/")[-1]
                                form_schema = schemas.get(ref_name, {})
                            props = form_schema.get("properties", {})
                            for prop_name, prop_info in props.items():
                                if prop_info.get("format") == "binary" or prop_info.get("type") == "string" and "file" in prop_name.lower() or "audio" in prop_name.lower():
                                    field_map[route] = prop_name
                                    upload_candidates.append((route, prop_name))
                                    break

                if not all_routes:
                    all_routes = list(paths.keys())

                def _apply_ui():
                    self.endpoint_field_map = field_map
                    if all_routes:
                        self.endpoint_combo["values"] = all_routes
                    # 优先自动选中支持文件上传的 POST 接口
                    if upload_candidates:
                        best_route, best_field = upload_candidates[0]
                        self.endpoint_var.set(best_route)
                        self.field_var.set(best_field)
                        self.log(f"★ 已自动锁定音频上传接口: {best_route} (上传字段: {best_field})")
                    elif all_routes:
                        self.endpoint_var.set(all_routes[0])
                        self.log(f"已选中接口: {all_routes[0]}，请核对上传字段名。")

                    self.save_config(silent=False)
                    messagebox.showinfo(
                        "接口探测完成",
                        f"已从服务端列出 {len(all_routes)} 个接口并存入 config.json！\n\n"
                        f"当前选中路径: {self.endpoint_var.get()}\n"
                        f"上传字段名: {self.field_var.get()}"
                    )

                self.root.after(0, _apply_ui)

            except Exception as e:
                self.log(f"探测接口失败: {e}")
                self.root.after(0, lambda: messagebox.showerror("探测失败", f"获取接口列表失败：\n{e}"))

        threading.Thread(target=_worker, daemon=True).start()

    # ================= 核心切片与 API 调用逻辑 =================
    def get_ffprobe_path(self) -> str:
        ff = Path(self.ffmpeg_var.get().strip())
        if ff.is_file():
            for candidate in ("ffprobe.exe", "ffprobe.EXE", "ffprobe"):
                probe = ff.with_name(candidate)
                if probe.is_file():
                    return str(probe)
        return "ffprobe"

    def get_duration(self, media_path: Path) -> float:
        cmd = [
            self.get_ffprobe_path(),
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(media_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return float(res.stdout.strip())

    def split_audio(self, media_path: Path, cache_dir: Path, chunk_sec: int) -> list[tuple[Path, float]]:
        total_dur = self.get_duration(media_path)
        self.log(f"文件总时长: {total_dur:.1f} 秒 ({total_dur/60:.1f} 分钟)")
        chunks = []
        start = 0.0
        idx = 1
        ffmpeg_bin = self.ffmpeg_var.get().strip()

        while start < total_dur:
            if not self.is_running:
                break
            out_wav = cache_dir / f"chunk_{idx:03d}.wav"
            cmd = [
                ffmpeg_bin, "-y",
                "-ss", str(start),
                "-t", str(chunk_sec),
                "-i", str(media_path),
                "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
                str(out_wav),
            ]
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            chunks.append((out_wav, start))
            start += chunk_sec
            idx += 1
        return chunks

    def request_transcribe(self, wav_path: Path) -> str:
            base_url = self.get_base_url()
            url = base_url + "/" + self.endpoint_var.get().strip().lstrip("/")
            field_name = self.field_var.get().strip() or "file"

            # 1. 提交异步任务到 POST /api/jobs
            with open(wav_path, "rb") as f:
                files = {field_name: (wav_path.name, f, "audio/wav")}
                resp = requests.post(url, files=files, timeout=120)
                resp.raise_for_status()

            data = resp.json() if "application/json" in resp.headers.get("Content-Type", "") else {}
            if not isinstance(data, dict):
                return resp.text

            # 兼容返回结构: {"id": "..."} / {"job_id": "..."} / {"job": {"id": "..."}}
            job_id = (
                data.get("job_id")
                or data.get("id")
                or (data.get("job", {}).get("id") if isinstance(data.get("job"), dict) else None)
            )

            # 如果没有返回 job_id，说明是同步返回，直接解析
            if not job_id:
                return self._extract_srt_from_dict(data)

            self.log(f"    已创建后台任务 job_id={job_id}，等待 GPU 推理完成...")

            # 2. 轮询 GET /api/jobs/{job_id} 等待推理完成
            while self.is_running:
                time.sleep(2)
                st_resp = requests.get(f"{base_url}/api/jobs/{job_id}", timeout=30)
                st_resp.raise_for_status()
                st_data = st_resp.json()
                job_obj = st_data.get("job", st_data) if isinstance(st_data, dict) else {}

                status = str(job_obj.get("status", "")).lower()
                if status in ("completed", "done", "succeeded", "finished"):
                    # 3. 推理完成后，从 GET /api/jobs/{job_id}/segments 拉取分段字幕
                    seg_resp = requests.get(f"{base_url}/api/jobs/{job_id}/segments", timeout=30)
                    if seg_resp.status_code == 200:
                        return self._extract_srt_from_dict(seg_resp.json())
                    # 兜底尝试从 job_obj 本身或 /download 接口获取
                    dl_resp = requests.get(f"{base_url}/api/jobs/{job_id}/download", timeout=30)
                    if dl_resp.status_code == 200:
                        return dl_resp.text
                    return self._extract_srt_from_dict(job_obj)

                elif status in ("failed", "error", "cancelled"):
                    err_msg = job_obj.get("error") or job_obj.get("message") or str(job_obj)
                    raise RuntimeError(f"服务端推理失败 (job_id={job_id}): {err_msg}")

            return ""

    def _extract_srt_from_dict(self, data) -> str:
        """兼容 list[segment] 或 dict 包装的 segments/srt 返回格式"""
        if isinstance(data, str):
            return data

        # 情况 1：/api/jobs/{job_id}/segments 直接返回列表 [...] 或 {"segments": [...]}
        segments = None
        if isinstance(data, list):
            segments = data
        elif isinstance(data, dict):
            for key in ("srt", "subtitle", "subtitles", "text"):
                if key in data and isinstance(data[key], str) and data[key].strip():
                    return data[key]
            for key in ("segments", "items", "results", "data"):
                if key in data and isinstance(data[key], list):
                    segments = data[key]
                    break

        if segments is not None:
            lines = []
            for i, seg in enumerate(segments, 1):
                if not isinstance(seg, dict):
                    continue
                # 兼容 start / start_time / begin 等常见字段名
                start_val = seg.get("start") if seg.get("start") is not None else seg.get("start_time", 0)
                end_val = seg.get("end") if seg.get("end") is not None else seg.get("end_time", 0)
                st = self._sec_to_srt_time(float(start_val))
                et = self._sec_to_srt_time(float(end_val))

                spk = seg.get("speaker") or seg.get("speaker_id") or seg.get("spk") or ""
                txt = str(seg.get("text") or seg.get("content") or "").strip()
                if not txt:
                    continue
                prefix = f"[{spk}] " if spk else ""
                lines.append(f"{i}\n{st} --> {et}\n{prefix}{txt}")
            return "\n\n".join(lines)

        return json.dumps(data, ensure_ascii=False)

    def start_pipeline(self):
        ffmpeg_cmd = self.ffmpeg_var.get().strip()
        if not Path(ffmpeg_cmd).is_file() and not shutil.which(ffmpeg_cmd):
            messagebox.showerror(
                "缺少 FFmpeg",
                f"未找到 FFmpeg 可执行文件：\n{ffmpeg_cmd}\n\n"
                f"请确认 {LOCAL_FFMPEG} 存在，或在上方【FFmpeg路径】中手动选择。"
            )
            return

        media_str = self.file_path_var.get().strip()
        if not media_str or not Path(media_str).is_file():
            messagebox.showwarning("提示", "请先选择一个有效的音视频文件！")
            return
        try:
            chunk_sec = int(self.chunk_sec_var.get().strip())
            if chunk_sec < 10:
                raise ValueError
        except ValueError:
            messagebox.showwarning("提示", "单段时长必须是大于 10 的整数秒！")
            return

        # 启动前自动保存当前配置到本地 config.json
        self.save_config(silent=True)

        self.is_running = True
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.chunk_results.clear()

        threading.Thread(target=self._run_worker, args=(Path(media_str), chunk_sec), daemon=True).start()

    def stop_pipeline(self):
        self.is_running = False
        self.log("正在请求停止当前队列（当前正在推理的片段完成后停止）...")

    def _run_worker(self, media_path: Path, chunk_sec: int):
        cache_dir = media_path.parent / f".moss_cache_{media_path.stem}"
        cache_dir.mkdir(exist_ok=True)
        meta_file = cache_dir / "chunks_meta.json"

        try:
            self.set_status("正在切分音频...", 5)
            self.log(f"开始处理: {media_path.name}，缓存目录: {cache_dir}")
            chunks = self.split_audio(media_path, cache_dir, chunk_sec)
            total = len(chunks)
            self.log(f"音频切分完成，共 {total} 段。")

            for idx, (wav_path, offset_sec) in enumerate(chunks, 1):
                if not self.is_running:
                    self.log("任务已手动中止。")
                    break

                self.set_status(f"转录中 ({idx}/{total})", (idx - 1) / total * 100)
                self.log(f"[{idx}/{total}] 正在发送 {wav_path.name} (偏移 {offset_sec:.1f}s) 到服务器...")
                t0 = time.time()
                raw_srt = self.request_transcribe(wav_path)
                elapsed = time.time() - t0
                self.log(f"[{idx}/{total}] 转录完成，耗时 {elapsed:.1f}s")

                (cache_dir / f"chunk_{idx:03d}.srt").write_text(raw_srt, encoding="utf-8")
                speakers = self.extract_speakers_from_srt(raw_srt)
                self.chunk_results.append({
                    "index": idx,
                    "offset": offset_sec,
                    "raw_srt": raw_srt,
                    "speakers": speakers,
                })
                meta_file.write_text(json.dumps(self.chunk_results, ensure_ascii=False, indent=2), encoding="utf-8")

            if self.is_running:
                self.set_status("全部转录完成", 100)
                self.log("所有分段转录完成！请切换到【分段人物独立命名与导出】选项卡核对人名并导出。")
                self.root.after(0, self.populate_speaker_ui)
                self.root.after(0, lambda: self.notebook.select(1))

        except Exception as e:
            self.log(f"执行出错: {e}")
            self.set_status("发生错误", None)
            self.root.after(0, lambda: messagebox.showerror("运行出错", str(e)))
        finally:
            self.is_running = False
            self.root.after(0, lambda: self.start_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))

    # ================= 说话人解析与动态表单 =================
    def extract_speakers_from_srt(self, raw_text: str) -> dict[str, str]:
        speakers = {}
        for line in raw_text.splitlines():
            line = line.strip()
            if not line or "-->" in line or line.isdigit():
                continue
            m = self.SPEAKER_LINE_RE.match(line)
            if m:
                spk_id = m.group(1).strip()
                sample = m.group(2).strip()
                if spk_id not in speakers and sample:
                    speakers[spk_id] = sample[:45] + ("..." if len(sample) > 45 else "")
        return speakers

    def load_cached_chunks(self):
        media_str = self.file_path_var.get().strip()
        if not media_str:
            messagebox.showwarning("提示", "请先在上方选择对应的原音视频文件，以便定位缓存目录。")
            return
        media_path = Path(media_str)
        meta_file = media_path.parent / f".moss_cache_{media_path.stem}" / "chunks_meta.json"
        if not meta_file.is_file():
            messagebox.showinfo("提示", f"未找到该文件的缓存记录:\n{meta_file}")
            return
        self.chunk_results = json.loads(meta_file.read_text(encoding="utf-8"))
        self.populate_speaker_ui()
        self.log(f"已从缓存加载 {len(self.chunk_results)} 个分段结果。")

    def populate_speaker_ui(self):
        for widget in self.speaker_list_frame.winfo_children():
            widget.destroy()
        self.speaker_vars.clear()

        if not self.chunk_results:
            ttk.Label(self.speaker_list_frame, text="暂无分段数据，请先执行转录。").pack(pady=20)
            return

        for item in self.chunk_results:
            c_idx = item["index"]
            offset = item["offset"]
            speakers = item["speakers"]

            m, s = divmod(int(offset), 60)
            h, m = divmod(m, 60)
            time_tag = f"{h:02d}:{m:02d}:{s:02d}"

            group = ttk.LabelFrame(
                self.speaker_list_frame,
                text=f"第 {c_idx} 段 (起始时间 {time_tag})",
                padding=8
            )
            group.pack(fill="x", padx=6, pady=5)

            if not speakers:
                ttk.Label(group, text="本段未检测到带编号的说话人标签（将原样保留字幕内容）。", foreground="gray").pack(anchor="w")
                continue

            for spk_id, sample_text in speakers.items():
                row = ttk.Frame(group)
                row.pack(fill="x", pady=2)

                ttk.Label(row, text=f"原标签 [{spk_id}]  →  命名为:", width=24).pack(side="left")
                name_var = tk.StringVar(value="")
                self.speaker_vars[(c_idx, spk_id)] = name_var
                ttk.Entry(row, textvariable=name_var, width=18).pack(side="left", padx=(4, 12))

                ttk.Label(row, text=f"首句参考: “{sample_text}”", foreground="#555555").pack(side="left")

    # ================= 时间轴偏移与命名替换导出 =================
    @staticmethod
    def _sec_to_srt_time(total_sec: float) -> str:
        total_ms = int(round(total_sec * 1000))
        h = total_ms // 3600000
        rem = total_ms % 3600000
        m = rem // 60000
        rem %= 60000
        s = rem // 1000
        ms = rem % 1000
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    @staticmethod
    def _shift_time_str(time_str: str, offset_sec: float) -> str:
        h, m, s_ms = time_str.strip().split(":")
        s, ms = s_ms.replace(".", ",").split(",")
        total_ms = (int(h) * 3600 + int(m) * 60 + int(s)) * 1000 + int(ms)
        total_ms += int(round(offset_sec * 1000))
        return MossClientGUI._sec_to_srt_time(total_ms / 1000.0)

    def replace_speakers_in_text(self, text: str, c_idx: int) -> str:
        for (chunk_i, spk_id), var in self.speaker_vars.items():
            if chunk_i != c_idx:
                continue
            new_name = var.get().strip()
            if not new_name:
                continue
            pattern = re.compile(rf"(?:\[|【)?{re.escape(spk_id)}(?:\]|】|:|：)\s*")
            text = pattern.sub(f"[{new_name}] ", text)
        return text

    def export_final_subtitles(self):
        if not self.chunk_results:
            messagebox.showwarning("提示", "没有可导出的转录数据！")
            return

        media_path = Path(self.file_path_var.get().strip())
        default_srt = media_path.with_suffix(".srt") if media_path.name else Path("output.srt")

        save_path = filedialog.asksaveasfilename(
            title="保存合并后的 SRT 字幕与 TXT 文稿",
            initialdir=str(default_srt.parent),
            initialfile=default_srt.name,
            defaultextension=".srt",
            filetypes=[("SRT 字幕文件", "*.srt")]
        )
        if not save_path:
            return

        merged_srt_blocks = []
        merged_txt_lines = []
        seq_num = 1
        chunk_sec = int(self.chunk_sec_var.get().strip() or DEFAULT_CONFIG["chunk_seconds"])

        for item in self.chunk_results:
            c_idx = item["index"]
            offset = float(item["offset"])
            processed_text = self.replace_speakers_in_text(item["raw_srt"], c_idx).strip()
            if not processed_text:
                continue

            m_off, s_off = divmod(int(offset), 60)
            h_off, m_off = divmod(m_off, 60)
            merged_txt_lines.append(f"\n=== 第 {c_idx} 段 ({h_off:02d}:{m_off:02d}:{s_off:02d}) ===")

            if "-->" in processed_text:
                blocks = re.split(r"\r?\n\r?\n", processed_text)
                for block in blocks:
                    lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
                    time_idx = next((i for i, ln in enumerate(lines) if "-->" in ln), None)
                    if time_idx is None:
                        continue
                    try:
                        st_raw, et_raw = lines[time_idx].split("-->")
                        new_st = self._shift_time_str(st_raw, offset)
                        new_et = self._shift_time_str(et_raw, offset)
                    except Exception:
                        continue
                    content_lines = lines[time_idx + 1:]
                    if not content_lines:
                        continue
                    merged_srt_blocks.append(f"{seq_num}\n{new_st} --> {new_et}\n" + "\n".join(content_lines))
                    merged_txt_lines.append(f"[{new_st[:8]}] " + " ".join(content_lines))
                    seq_num += 1
            else:
                st_str = self._sec_to_srt_time(offset)
                et_str = self._sec_to_srt_time(offset + chunk_sec)
                merged_srt_blocks.append(f"{seq_num}\n{st_str} --> {et_str}\n{processed_text}")
                merged_txt_lines.append(processed_text)
                seq_num += 1

        srt_out = Path(save_path)
        txt_out = srt_out.with_suffix(".txt")

        srt_out.write_text("\n\n".join(merged_srt_blocks) + "\n", encoding="utf-8")
        txt_out.write_text("\n".join(merged_txt_lines).strip() + "\n", encoding="utf-8")

        self.log(f"导出成功！SRT: {srt_out} | 纯文本: {txt_out}")
        messagebox.showinfo("导出完成", f"字幕已成功合并并导出：\n\n1. {srt_out}\n2. {txt_out}")


if __name__ == "__main__":
    root = tk.Tk()
    app = MossClientGUI(root)
    root.mainloop()