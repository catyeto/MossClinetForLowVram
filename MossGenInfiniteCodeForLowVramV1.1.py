import json
import os
import re
import shutil
import subprocess
import threading
import time
import webbrowser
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
    "api_endpoint": "/api/jobs",
    "upload_field": "file",
    "chunk_seconds": "300",
    "ffmpeg_path": str(LOCAL_FFMPEG) if LOCAL_FFMPEG.is_file() else "ffmpeg",
    "discovered_endpoints": ["/api/jobs"],
}
# ========================================================


class MossClientGUI:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("MOSS 长音频自动切片队列推送 & WebUI校对后合并导出工具")
        self.root.geometry("980x740")
        self.root.minsize(880, 650)

        self.config = self.load_config()
        self.is_running = False
        self.jobs_manifest = []  # [{"index": 1, "offset": 0.0, "job_id": "...", "filename": "..."}]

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
        # 1. 参数配置区
        cfg_frame = ttk.LabelFrame(self.root, text="1. 服务与切片参数配置 (自动保存至 config.json)", padding=10)
        cfg_frame.pack(fill="x", padx=10, pady=6)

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
            width=20,
        )
        self.endpoint_combo.pack(side="left", padx=(4, 10))

        ttk.Label(row1, text="上传字段:").pack(side="left")
        self.field_var = tk.StringVar(value=self.config["upload_field"])
        ttk.Entry(row1, textvariable=self.field_var, width=8).pack(side="left", padx=(4, 10))

        ttk.Button(row1, text="探测接口", command=self.discover_server_endpoints).pack(side="left", padx=3)
        ttk.Button(row1, text="打开 WebUI 校对页面", command=self.open_webui).pack(side="left", padx=3)

        row2 = ttk.Frame(cfg_frame)
        row2.pack(fill="x", pady=3)

        ttk.Label(row2, text="单段时长(秒):").pack(side="left")
        self.chunk_sec_var = tk.StringVar(value=self.config["chunk_seconds"])
        ttk.Entry(row2, textvariable=self.chunk_sec_var, width=8).pack(side="left", padx=(4, 4))
        ttk.Label(row2, text="(显存8G建议180-300s 12g显存可以尝试500s)", foreground="gray").pack(side="left", padx=(0, 15))

        ttk.Label(row2, text="FFmpeg路径:").pack(side="left")
        self.ffmpeg_var = tk.StringVar(value=self.config["ffmpeg_path"])
        ttk.Entry(row2, textvariable=self.ffmpeg_var, width=42).pack(side="left", padx=(4, 4), fill="x", expand=True)
        ttk.Button(row2, text="浏览...", command=self.browse_ffmpeg).pack(side="left")

        # 2. 两步协同工作流控制区
        work_frame = ttk.LabelFrame(self.root, text="2. 协同工作流：第一步批量上传排队 → 第二步WebUI校对 → 第三步拉取合并导出", padding=10)
        work_frame.pack(fill="x", padx=10, pady=6)

        frow1 = ttk.Frame(work_frame)
        frow1.pack(fill="x", pady=3)

        ttk.Label(frow1, text="目标文件:").pack(side="left")
        self.file_path_var = tk.StringVar()
        ttk.Entry(frow1, textvariable=self.file_path_var, width=68).pack(side="left", padx=(4, 6), fill="x", expand=True)
        ttk.Button(frow1, text="选择音视频...", command=self.browse_audio).pack(side="left")

        frow2 = ttk.Frame(work_frame)
        frow2.pack(fill="x", pady=(8, 2))

        self.upload_btn = ttk.Button(
            frow2,
            text="① 切分并全部上传到服务器队列",
            command=self.start_batch_upload,
        )
        self.upload_btn.pack(side="left", padx=(0, 8))

        self.pull_btn = ttk.Button(
            frow2,
            text="③ 从服务器拉取全部校对结果并合并导出",
            command=self.start_batch_pull_and_export,
        )
        self.pull_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = ttk.Button(frow2, text="■ 中止", command=self.stop_task, state="disabled")
        self.stop_btn.pack(side="left", padx=(0, 10))

        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(frow2, variable=self.progress_var, maximum=100)
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.status_label = ttk.Label(frow2, text="就绪", width=16, anchor="e")
        self.status_label.pack(side="right")

        # 3. 任务清单表格 + 日志区
        paned = ttk.PanedWindow(self.root, orient="vertical")
        paned.pack(fill="both", expand=True, padx=10, pady=6)

        # 上半部分：分段任务状态表
        table_frame = ttk.LabelFrame(paned, text="分段任务队列清单 (自动记录 job_id 与时间偏移)", padding=6)
        paned.add(table_frame, weight=1)

        cols = ("idx", "time", "filename", "job_id", "status")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", height=7)
        self.tree.heading("idx", text="段号")
        self.tree.heading("time", text="起始时间")
        self.tree.heading("filename", text="切片任务名")
        self.tree.heading("job_id", text="服务端 Job ID")
        self.tree.heading("status", text="当前状态")

        self.tree.column("idx", width=55, anchor="center")
        self.tree.column("time", width=95, anchor="center")
        self.tree.column("filename", width=260, anchor="w")
        self.tree.column("job_id", width=260, anchor="w")
        self.tree.column("status", width=150, anchor="center")

        tree_scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")

        # 下半部分：运行日志
        log_frame = ttk.LabelFrame(paned, text="运行日志", padding=6)
        paned.add(log_frame, weight=1)

        self.log_text = scrolledtext.ScrolledText(log_frame, height=10, state="disabled", font=("Consolas", 9))
        self.log_text.pack(fill="both", expand=True)

    # ================= 基础辅助 =================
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

    def get_base_url(self) -> str:
        return f"http://{self.ip_var.get().strip()}:{self.port_var.get().strip()}"

    def open_webui(self):
        url = self.get_base_url()
        self.log(f"正在浏览器中打开 MOSS WebUI 校对页面: {url}")
        webbrowser.open(url)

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
            self._try_load_manifest(Path(path))

    def get_manifest_path(self, media_path: Path) -> Path:
        cache_dir = media_path.parent / f".moss_cache_{media_path.stem}"
        cache_dir.mkdir(exist_ok=True)
        return cache_dir / "jobs_manifest.json"

    def _try_load_manifest(self, media_path: Path):
        mf = media_path.parent / f".moss_cache_{media_path.stem}" / "jobs_manifest.json"
        if mf.is_file():
            try:
                self.jobs_manifest = json.loads(mf.read_text(encoding="utf-8"))
                self._refresh_tree()
                self.log(f"已自动加载该文件的历史上传任务记录（共 {len(self.jobs_manifest)} 段），可直接点击【③ 拉取合并导出】。")
            except Exception:
                pass

    def _refresh_tree(self):
        def _update():
            for row in self.tree.get_children():
                self.tree.delete(row)
            for item in self.jobs_manifest:
                offset = float(item.get("offset", 0))
                m, s = divmod(int(offset), 60)
                h, m = divmod(m, 60)
                t_str = f"{h:02d}:{m:02d}:{s:02d}"
                self.tree.insert(
                    "", "end",
                    values=(item["index"], t_str, item["filename"], item["job_id"], item.get("status", "已提交"))
                )
        self.root.after(0, _update)

    def discover_server_endpoints(self):
        base_url = self.get_base_url()
        self.log(f"正在探测 {base_url}/openapi.json ...")
        def _worker():
            try:
                spec = requests.get(f"{base_url}/openapi.json", timeout=8).json()
                paths = spec.get("paths", {})
                post_routes = [r for r, m in paths.items() if "post" in {k.lower() for k in m.keys()}]
                if post_routes:
                    self.root.after(0, lambda: self.endpoint_combo.config(values=post_routes))
                    if "/api/jobs" in post_routes:
                        self.root.after(0, lambda: self.endpoint_var.set("/api/jobs"))
                    self.save_config(silent=False)
                    self.log(f"探测完成，发现 POST 接口: {post_routes}")
            except Exception as e:
                self.log(f"探测失败: {e}")
        threading.Thread(target=_worker, daemon=True).start()

    # ================= FFmpeg 切片 =================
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
            m, s = divmod(int(start), 60)
            chunk_name = f"{idx:02d}_{media_path.stem[:18]}_{m:02d}m{s:02d}s.wav"
            out_wav = cache_dir / chunk_name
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

    # ================= 第一步：全部切片并批量推送到服务器队列 =================
    def start_batch_upload(self):
        ffmpeg_cmd = self.ffmpeg_var.get().strip()
        if not Path(ffmpeg_cmd).is_file() and not shutil.which(ffmpeg_cmd):
            messagebox.showerror("缺少 FFmpeg", f"未找到 FFmpeg：\n{ffmpeg_cmd}")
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

        self.save_config(silent=True)
        self.is_running = True
        self.upload_btn.config(state="disabled")
        self.pull_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.jobs_manifest.clear()
        self._refresh_tree()

        threading.Thread(target=self._upload_worker, args=(Path(media_str), chunk_sec), daemon=True).start()

    def _upload_worker(self, media_path: Path, chunk_sec: int):
        cache_dir = media_path.parent / f".moss_cache_{media_path.stem}"
        cache_dir.mkdir(exist_ok=True)
        manifest_file = cache_dir / "jobs_manifest.json"
        base_url = self.get_base_url()
        post_url = base_url + "/" + self.endpoint_var.get().strip().lstrip("/")
        field_name = self.field_var.get().strip() or "file"

        try:
            self.set_status("正在切分音频...", 5)
            self.log(f"开始切分: {media_path.name}")
            chunks = self.split_audio(media_path, cache_dir, chunk_sec)
            total = len(chunks)
            self.log(f"切分完成，共 {total} 段，正在批量推送到服务端排队...")

            for idx, (wav_path, offset_sec) in enumerate(chunks, 1):
                if not self.is_running:
                    self.log("上传已手动中止。")
                    break

                self.set_status(f"推送中 ({idx}/{total})", idx / total * 100)
                with open(wav_path, "rb") as f:
                    files = {field_name: (wav_path.name, f, "audio/wav")}
                    resp = requests.post(post_url, files=files, timeout=120)
                    resp.raise_for_status()

                data = resp.json()
                job_id = (
                    data.get("job_id")
                    or data.get("id")
                    or (data.get("job", {}).get("id") if isinstance(data.get("job"), dict) else None)
                )
                if not job_id:
                    raise RuntimeError(f"服务端未返回 job_id，响应内容: {data}")

                self.jobs_manifest.append({
                    "index": idx,
                    "offset": offset_sec,
                    "filename": wav_path.name,
                    "job_id": str(job_id),
                    "status": "已入队 (服务端推理中)",
                })
                manifest_file.write_text(json.dumps(self.jobs_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                self._refresh_tree()
                self.log(f"[{idx}/{total}] 已推送 {wav_path.name} -> job_id: {job_id}")
                time.sleep(0.3)

            if self.is_running:
                self.set_status("全部已推送入队", 100)
                self.log("★ 所有分段已全部上传至服务器队列！请打开 WebUI 等待推理并完成人工校对后，点击【③ 拉取合并导出】。")
                self.root.after(0, lambda: messagebox.showinfo(
                    "全部上传完成",
                    f"共 {len(self.jobs_manifest)} 段音频已全部推送到服务端队列！\n\n"
                    f"1. 服务端正在后台自动逐段推理（可点击【打开 WebUI 校对页面】查看进度）；\n"
                    f"2. 等全部变成“待校对”并在网页上修改好人名和错字后，回到本软件点击【③ 从服务器拉取全部校对结果并合并导出】即可。"
                ))

        except Exception as e:
            self.log(f"批量上传出错: {e}")
            self.set_status("上传出错", None)
            self.root.after(0, lambda: messagebox.showerror("上传出错", str(e)))
        finally:
            self.is_running = False
            self.root.after(0, lambda: self.upload_btn.config(state="normal"))
            self.root.after(0, lambda: self.pull_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))

    # ================= 第三步：从服务器批量拉取校对后的结果并合并导出 =================
    def start_batch_pull_and_export(self):
        media_str = self.file_path_var.get().strip()
        if not media_str:
            messagebox.showwarning("提示", "请先选择对应的原始音视频文件！")
            return

        media_path = Path(media_str)
        if not self.jobs_manifest:
            self._try_load_manifest(media_path)
        if not self.jobs_manifest:
            messagebox.showwarning("提示", "未找到该文件的上传任务记录（jobs_manifest.json），请先执行第一步上传！")
            return

        save_path = filedialog.asksaveasfilename(
            title="保存合并后的最终 SRT 字幕与 TXT 文稿",
            initialdir=str(media_path.parent),
            initialfile=media_path.with_suffix(".srt").name,
            defaultextension=".srt",
            filetypes=[("SRT 字幕文件", "*.srt")]
        )
        if not save_path:
            return

        self.is_running = True
        self.upload_btn.config(state="disabled")
        self.pull_btn.config(state="disabled")
        self.stop_btn.config(state="normal")

        threading.Thread(
            target=self._pull_and_export_worker,
            args=(media_path, Path(save_path)),
            daemon=True,
        ).start()

    @staticmethod
    def _extract_speaker_mapping(job_obj: dict, segments: list) -> dict[str, str]:
        """
        从 GET /api/jobs/{job_id} 或 segments 中自动提取 WebUI 保存的说话人映射表
        例如 {"S01": "刘总", "S02": "提问嘉宾"}
        """
        mapping = {}

        def _scan_dict(obj):
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if isinstance(k, str) and re.match(r"^(S\d+|SPEAKER[_\s]?\d+)$", k, re.IGNORECASE):
                        if isinstance(v, str) and v.strip() and v.strip().upper() != k.upper():
                            mapping[k.upper()] = v.strip()
                        elif isinstance(v, dict):
                            name = v.get("name") or v.get("label") or v.get("display_name")
                            if isinstance(name, str) and name.strip() and name.strip().upper() != k.upper():
                                mapping[k.upper()] = name.strip()
                    else:
                        _scan_dict(v)
            elif isinstance(obj, list):
                for item in obj:
                    _scan_dict(item)

        _scan_dict(job_obj)

        for seg in segments:
            if not isinstance(seg, dict):
                continue
            raw_spk = str(seg.get("speaker") or seg.get("speaker_id") or "").strip().upper()
            alias = str(
                seg.get("speaker_name")
                or seg.get("display_name")
                or seg.get("speaker_label")
                or seg.get("name")
                or ""
            ).strip()
            if raw_spk and alias and alias.upper() != raw_spk:
                mapping[raw_spk] = alias

        return mapping

    @staticmethod
    def _clean_and_replace_text(raw_text: str, spk_map: dict[str, str], fallback_spk: str = "") -> str:
        """
        清理 MOSS 原始文本中内嵌的 [0.01][S01] 标签，并将 S01 替换为 WebUI 校对后的人名
        """
        m = re.match(r"^(?:\[\d+(?:\.\d+)?\])*\s*(?:\[(S\d+|SPEAKER[_\s]?\d+)\])?\s*(.*)$", raw_text.strip(), re.IGNORECASE)
        detected_spk = fallback_spk
        content = raw_text.strip()

        if m:
            if m.group(1):
                detected_spk = m.group(1).strip()
            content = m.group(2).strip()

        content = re.sub(r"\[\d+\.\d+\]", "", content).strip()

        if detected_spk:
            real_name = spk_map.get(detected_spk.upper(), detected_spk)
            return f"[{real_name}] {content}"
        return content

    def _pull_and_export_worker(self, media_path: Path, srt_out_path: Path):
        base_url = self.get_base_url()
        manifest_file = media_path.parent / f".moss_cache_{media_path.stem}" / "jobs_manifest.json"
        total = len(self.jobs_manifest)

        merged_srt_blocks = []
        merged_txt_lines = []
        seq_num = 1
        unfinished_jobs = []

        try:
            for i, item in enumerate(self.jobs_manifest, 1):
                if not self.is_running:
                    break

                job_id = item["job_id"]
                offset = float(item["offset"])
                self.set_status(f"拉取中 ({i}/{total})", i / total * 100)

                # 1. 查询当前任务完整详情（含 WebUI 保存的说话人重命名映射）
                st_resp = requests.get(f"{base_url}/api/jobs/{job_id}", timeout=30)
                st_resp.raise_for_status()
                st_data = st_resp.json()
                job_obj = st_data.get("job", st_data) if isinstance(st_data, dict) else {}
                status = str(job_obj.get("status", "unknown"))
                item["status"] = status

                # 2. 拉取分段字幕
                seg_resp = requests.get(f"{base_url}/api/jobs/{job_id}/segments", timeout=30)
                segments = []
                if seg_resp.status_code == 200:
                    seg_json = seg_resp.json()
                    if isinstance(seg_json, list):
                        segments = seg_json
                    elif isinstance(seg_json, dict):
                        for k in ("segments", "items", "results", "data"):
                            if isinstance(seg_json.get(k), list):
                                segments = seg_json[k]
                                break

                if not segments:
                    unfinished_jobs.append(f"第 {item['index']} 段 ({item['filename']}) - 状态: {status}")
                    self.log(f"[{i}/{total}] 警告: {item['filename']} 尚未生成字幕段落 (状态: {status})")
                    continue

                # 3. 提取 WebUI 人物命名映射表
                spk_map = self._extract_speaker_mapping(job_obj, segments)
                if spk_map:
                    self.log(f"[{i}/{total}] 检测到 WebUI 人物命名映射: {spk_map}")
                else:
                    self.log(f"[{i}/{total}] 未检测到独立人物映射字段 (job keys: {list(job_obj.keys())})")

                item["status"] = f"已拉取 ({len(segments)}句)"
                m_off, s_off = divmod(int(offset), 60)
                h_off, m_off = divmod(m_off, 60)
                merged_txt_lines.append(f"\n=== 第 {item['index']} 段 ({h_off:02d}:{m_off:02d}:{s_off:02d}) ===")

                for seg in segments:
                    if not isinstance(seg, dict):
                        continue
                    start_val = float(seg.get("start") if seg.get("start") is not None else seg.get("start_time", 0))
                    end_val = float(seg.get("end") if seg.get("end") is not None else seg.get("end_time", 0))
                    new_st = self._sec_to_srt_time(start_val + offset)
                    new_et = self._sec_to_srt_time(end_val + offset)

                    raw_spk = str(seg.get("speaker") or seg.get("speaker_id") or "").strip()
                    raw_txt = str(seg.get("text") or seg.get("content") or "").strip()
                    if not raw_txt:
                        continue

                    line_content = self._clean_and_replace_text(raw_txt, spk_map, raw_spk)
                    merged_srt_blocks.append(f"{seq_num}\n{new_st} --> {new_et}\n{line_content}")
                    merged_txt_lines.append(f"[{new_st[:8]}] {line_content}")
                    seq_num += 1

                self.log(f"[{i}/{total}] 成功拉取 {item['filename']} ({len(segments)} 条字幕)")

            manifest_file.write_text(json.dumps(self.jobs_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            self._refresh_tree()

            if unfinished_jobs:
                msg = "以下分段在服务端尚未推理完成，本次合并已跳过：\n\n" + "\n".join(unfinished_jobs)
                self.root.after(0, lambda: messagebox.showwarning("部分分段未完成", msg))

            if merged_srt_blocks:
                txt_out_path = srt_out_path.with_suffix(".txt")
                srt_out_path.write_text("\n\n".join(merged_srt_blocks) + "\n", encoding="utf-8")
                txt_out_path.write_text("\n".join(merged_txt_lines).strip() + "\n", encoding="utf-8")
                self.set_status("合并导出完成", 100)
                self.log(f"★ 合并导出成功！SRT: {srt_out_path} | TXT: {txt_out_path}")
                self.root.after(0, lambda: messagebox.showinfo(
                    "导出成功",
                    f"共合并 {seq_num - 1} 条校对后字幕！\n\nSRT 文件：{srt_out_path}\nTXT 文稿：{txt_out_path}"
                ))
            else:
                self.set_status("无有效字幕", None)

        except Exception as e:
            self.log(f"拉取导出出错: {e}")
            self.set_status("拉取出错", None)
            self.root.after(0, lambda: messagebox.showerror("拉取出错", str(e)))
        finally:
            self.is_running = False
            self.root.after(0, lambda: self.upload_btn.config(state="normal"))
            self.root.after(0, lambda: self.pull_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))

    def stop_task(self):
        self.is_running = False
        self.log("正在中止当前操作...")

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


if __name__ == "__main__":
    root = tk.Tk()
    app = MossClientGUI(root)
    root.mainloop()