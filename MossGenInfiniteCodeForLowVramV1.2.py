import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import webbrowser
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

try:
    import requests
except ImportError:
    raise SystemExit("缺少 requests 库 / Missing 'requests' package. Run: pip install requests")


# ==================== 全局路径与默认配置 ====================
# 兼容源码直接运行与 PyInstaller 打包后的 exe 目录
BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.json"
LOCALES_DIR = BASE_DIR / "locales"
LOCAL_FFMPEG = BASE_DIR / "runtime" / "bin" / "ffmpeg.exe"

DEFAULT_CONFIG = {
    "language": "zh",
    "server_ip": "127.0.0.1",
    "server_port": "7860",
    "api_endpoint": "/api/jobs",
    "upload_field": "file",
    "chunk_seconds": "300",
    "ffmpeg_path": str(LOCAL_FFMPEG) if LOCAL_FFMPEG.is_file() else "ffmpeg",
    "discovered_endpoints": ["/api/jobs"],
}

# 内置默认双语字典（首次运行自动释放到 locales/zh.json 和 locales/en.json，方便后续扩展其他语言）
BUILTIN_LOCALES = {
    "zh": {
        "_lang_name": "简体中文",
        "app_title": "MOSS 长音频切片转录与协同校对工作站",
        "header_title": "MOSS 音频切片转录与协同校对工作站",
        "header_subtitle": "8GB 显存优化 · 自动队列推送 · WebUI 校对联动 · 跨段人名同步合并",
        "lang_label": "界面语言:",
        "sec_config": "1. 服务端连接与本地切片参数",
        "lbl_ip": "服务器 IP:",
        "lbl_port": "端口:",
        "lbl_endpoint": "API 路径:",
        "lbl_field": "上传字段:",
        "btn_discover": "探测接口",
        "btn_webui": "打开 WebUI 校对",
        "lbl_chunk_sec": "单段时长(秒):",
        "lbl_chunk_hint": "(显存8G 建议 180-300s)",
        "lbl_ffmpeg": "FFmpeg 路径:",
        "btn_browse": "浏览...",
        "sec_workflow": "2. 三段式协同工作流（① 切片推送 → ② WebUI 校对 → ③ 拉取合并导出）",
        "lbl_target_file": "目标音视频:",
        "btn_select_media": "选择音视频文件...",
        "btn_step1_upload": "① 切分并批量上传排队",
        "btn_step3_pull": "③ 拉取校对结果并导出",
        "btn_stop": "■ 中止",
        "status_ready": "就绪",
        "sec_table": "3. 分段任务队列清单（自动持久化 job_id 与时间偏移）",
        "col_idx": "段号",
        "col_time": "起始偏移",
        "col_filename": "切片任务文件名",
        "col_job_id": "服务端 Job ID",
        "col_status": "任务状态",
        "sec_log": "4. 运行日志与控制台输出",
        "btn_clear_log": "清空日志",
        "msg_warn": "提示",
        "msg_err": "错误",
        "msg_info": "完成",
        "err_no_ffmpeg": "未找到 FFmpeg 可执行文件：\n{path}",
        "err_no_file": "请先选择一个有效的音视频文件！",
        "err_bad_sec": "单段时长必须是大于 10 的整数秒！",
        "err_no_manifest": "未找到该文件的历史上传任务记录（jobs_manifest.json），请先执行第一步上传！",
        "dlg_save_srt": "保存合并后的最终 SRT 字幕与 TXT 文稿",
        "dlg_upload_done_title": "全部上传入队完成",
        "dlg_upload_done_body": "共 {count} 段音频已全部推送到服务端队列！\n\n1. 服务端正在后台逐段推理（可点击【打开 WebUI 校对】查看进度）；\n2. 待全部显示“待校对”并在网页端改好人名和错字后，回到本软件点击【③ 拉取校对结果并导出】即可。",
        "dlg_partial_title": "部分分段尚未完成",
        "dlg_partial_body": "以下分段在服务端尚未推理完成，本次合并已跳过：\n\n{items}",
        "dlg_export_done_title": "合并导出成功",
        "dlg_export_done_body": "共合并 {count} 条校对后字幕！\n\nSRT 字幕：{srt}\nTXT 文稿：{txt}",
        "status_splitting": "正在切分音频...",
        "status_pushing": "推送中 ({cur}/{total})",
        "status_queued": "已入队 (服务端推理中)",
        "status_all_queued": "全部已推送入队",
        "status_pulling": "拉取中 ({cur}/{total})",
        "status_pulled_rows": "已拉取 ({rows}句)",
        "status_export_done": "合并导出完成",
        "status_aborted": "已中止",
        "log_saved_cfg": "配置已保存至本地: {path}",
        "log_loaded_manifest": "已自动加载历史任务记录（共 {count} 段），可直接点击【③ 拉取校对结果并导出】。",
        "log_discovering": "正在探测 {url}/openapi.json ...",
        "log_discover_ok": "探测完成，发现可用 POST 接口: {routes}",
        "log_discover_fail": "接口探测失败: {err}",
        "log_total_dur": "文件总时长: {sec:.1f} 秒 ({min:.1f} 分钟)",
        "log_split_start": "开始切分音视频: {name}",
        "log_split_done": "切分完成，共 {count} 段，正在批量推送至服务端...",
        "log_pushed_item": "[{cur}/{total}] 已推送 {name} -> job_id: {job_id}",
        "log_all_pushed": "★ 所有分段已全部上传至队列！请在 WebUI 完成校对后点击【③ 拉取校对结果并导出】。",
        "log_spk_map_found": "[{cur}/{total}] 检测到 WebUI 人物命名映射: {mapping}",
        "log_pulled_item": "[{cur}/{total}] 成功拉取 {name} ({rows} 条字幕)",
        "log_unfinished_item": "[{cur}/{total}] 警告: {name} 尚未生成字幕段落 (状态: {status})",
        "log_export_ok": "★ 合并导出成功！SRT: {srt} | TXT: {txt}",
    },
    "en": {
        "_lang_name": "English",
        "app_title": "MOSS Long-Audio Chunking & Collaborative Diarization Studio",
        "header_title": "MOSS Audio Chunking & Diarization Studio",
        "header_subtitle": "8GB VRAM Optimized · Batch Queueing · WebUI Proofread Sync · Cross-Chunk Speaker Mapping",
        "lang_label": "Language:",
        "sec_config": "1. Server Connection & Local Slicing Settings",
        "lbl_ip": "Server IP:",
        "lbl_port": "Port:",
        "lbl_endpoint": "API Route:",
        "lbl_field": "Form Field:",
        "btn_discover": "Discover API",
        "btn_webui": "Open WebUI",
        "lbl_chunk_sec": "Chunk Sec:",
        "lbl_chunk_hint": "(180-300s recommended for 8GB GPU)",
        "lbl_ffmpeg": "FFmpeg Path:",
        "btn_browse": "Browse...",
        "sec_workflow": "2. Three-Stage Workflow (① Split & Queue → ② WebUI Proofread → ③ Pull & Export)",
        "lbl_target_file": "Media File:",
        "btn_select_media": "Select Audio/Video...",
        "btn_step1_upload": "① Split & Batch Upload",
        "btn_step3_pull": "③ Pull Proofread & Export",
        "btn_stop": "■ Stop",
        "status_ready": "Ready",
        "sec_table": "3. Segment Job Queue (Auto-persisted job_id & time offsets)",
        "col_idx": "#",
        "col_time": "Start Offset",
        "col_filename": "Chunk Filename",
        "col_job_id": "Server Job ID",
        "col_status": "Status",
        "sec_log": "4. Execution Logs & Console Output",
        "btn_clear_log": "Clear Log",
        "msg_warn": "Notice",
        "msg_err": "Error",
        "msg_info": "Completed",
        "err_no_ffmpeg": "FFmpeg executable not found:\n{path}",
        "err_no_file": "Please select a valid audio or video file first!",
        "err_bad_sec": "Chunk duration must be an integer greater than 10 seconds!",
        "err_no_manifest": "No upload manifest (jobs_manifest.json) found for this file. Please run Step 1 first!",
        "dlg_save_srt": "Save Merged SRT Subtitles & TXT Transcript",
        "dlg_upload_done_title": "Batch Upload Completed",
        "dlg_upload_done_body": "All {count} audio chunks have been queued on the server!\n\n1. The server is processing chunks sequentially (click [Open WebUI] to monitor progress);\n2. Once all chunks are proofread and speaker names are updated in WebUI, click [③ Pull Proofread & Export].",
        "dlg_partial_title": "Some Chunks Incomplete",
        "dlg_partial_body": "The following chunks are not finished on the server and were skipped:\n\n{items}",
        "dlg_export_done_title": "Export Successful",
        "dlg_export_done_body": "Successfully merged {count} proofread subtitle lines!\n\nSRT File: {srt}\nTXT File: {txt}",
        "status_splitting": "Splitting audio...",
        "status_pushing": "Uploading ({cur}/{total})",
        "status_queued": "Queued (Processing)",
        "status_all_queued": "All Chunks Queued",
        "status_pulling": "Pulling ({cur}/{total})",
        "status_pulled_rows": "Pulled ({rows} lines)",
        "status_export_done": "Export Completed",
        "status_aborted": "Aborted",
        "log_saved_cfg": "Configuration saved to: {path}",
        "log_loaded_manifest": "Loaded existing job manifest ({count} chunks). Ready for Step 3 export.",
        "log_discovering": "Discovering endpoints from {url}/openapi.json ...",
        "log_discover_ok": "Discovery complete. POST routes found: {routes}",
        "log_discover_fail": "Endpoint discovery failed: {err}",
        "log_total_dur": "Total media duration: {sec:.1f}s ({min:.1f} min)",
        "log_split_start": "Splitting media: {name}",
        "log_split_done": "Split into {count} chunks. Pushing to server queue...",
        "log_pushed_item": "[{cur}/{total}] Pushed {name} -> job_id: {job_id}",
        "log_all_pushed": "★ All chunks queued! Proofread in WebUI, then click [③ Pull Proofread & Export].",
        "log_spk_map_found": "[{cur}/{total}] Detected WebUI speaker aliases: {mapping}",
        "log_pulled_item": "[{cur}/{total}] Pulled {name} ({rows} segments)",
        "log_unfinished_item": "[{cur}/{total}] Warning: {name} has no segments yet (status: {status})",
        "log_export_ok": "★ Exported successfully! SRT: {srt} | TXT: {txt}",
    },
}
# ============================================================


class MossClientGUI:
    # 现代设计系统色板
    COLORS = {
        "bg_main": "#F3F5F9",
        "bg_card": "#FFFFFF",
        "header_bg": "#0F172A",
        "header_fg": "#F8FAFC",
        "header_sub": "#94A3B8",
        "primary": "#2563EB",
        "primary_hover": "#1D4ED8",
        "accent": "#0D9488",
        "accent_hover": "#0F766E",
        "danger": "#DC2626",
        "danger_hover": "#B91C1C",
        "text_main": "#1E293B",
        "text_muted": "#64748B",
        "border": "#CBD5E1",
        "row_even": "#FFFFFF",
        "row_odd": "#F8FAFC",
        "console_bg": "#0F172A",
        "console_fg": "#E2E8F0",
    }

    def __init__(self, root: tk.Tk):
        self.root = root
        self.config = self.load_config()
        self.available_locales = self.init_locales()
        self.current_lang = self.config.get("language", "zh")
        if self.current_lang not in self.available_locales:
            self.current_lang = "zh"

        self.is_running = False
        self.jobs_manifest = []

        self._setup_styles()
        self._build_ui()
        self.apply_language(self.current_lang)

    # ================= 国际化语言包管理 =================
    def init_locales(self) -> dict[str, dict]:
        """初始化 locales/ 目录，释放内置 zh.json / en.json 并加载目录下所有自定义语言包"""
        LOCALES_DIR.mkdir(parents=True, exist_ok=True)
        for lang_code, content in BUILTIN_LOCALES.items():
            lang_file = LOCALES_DIR / f"{lang_code}.json"
            if not lang_file.is_file():
                try:
                    lang_file.write_text(json.dumps(content, ensure_ascii=False, indent=2), encoding="utf-8")
                except Exception:
                    pass

        loaded = {}
        for json_path in sorted(LOCALES_DIR.glob("*.json")):
            code = json_path.stem
            try:
                data = json.loads(json_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    base = BUILTIN_LOCALES.get(code, BUILTIN_LOCALES["en"]).copy()
                    base.update(data)
                    loaded[code] = base
            except Exception:
                pass

        return loaded if loaded else BUILTIN_LOCALES.copy()

    def t(self, key: str, **kwargs) -> str:
        """获取当前语言文本并格式化占位符"""
        lang_dict = self.available_locales.get(self.current_lang, BUILTIN_LOCALES["zh"])
        text = lang_dict.get(key) or BUILTIN_LOCALES["en"].get(key) or key
        if kwargs:
            try:
                return text.format(**kwargs)
            except Exception:
                return text
        return text

    def on_language_changed(self, _event=None):
        selected_label = self.lang_combo.get()
        for code, data in self.available_locales.items():
            if data.get("_lang_name", code) == selected_label:
                self.current_lang = code
                self.apply_language(code)
                self.save_config(silent=True)
                break

    def apply_language(self, lang_code: str):
        """动态刷新界面全部文案，无需重启软件"""
        self.current_lang = lang_code
        self.root.title(self.t("app_title"))

        self.header_title_lbl.config(text=self.t("header_title"))
        self.header_sub_lbl.config(text=self.t("header_subtitle"))
        self.lang_lbl.config(text=self.t("lang_label"))

        self.cfg_frame.config(text=self.t("sec_config"))
        self.lbl_ip.config(text=self.t("lbl_ip"))
        self.lbl_port.config(text=self.t("lbl_port"))
        self.lbl_endpoint.config(text=self.t("lbl_endpoint"))
        self.lbl_field.config(text=self.t("lbl_field"))
        self.btn_discover.config(text=self.t("btn_discover"))
        self.btn_webui.config(text=self.t("btn_webui"))
        self.lbl_chunk_sec.config(text=self.t("lbl_chunk_sec"))
        self.lbl_chunk_hint.config(text=self.t("lbl_chunk_hint"))
        self.lbl_ffmpeg.config(text=self.t("lbl_ffmpeg"))
        self.btn_browse_ffmpeg.config(text=self.t("btn_browse"))

        self.work_frame.config(text=self.t("sec_workflow"))
        self.lbl_target_file.config(text=self.t("lbl_target_file"))
        self.btn_select_media.config(text=self.t("btn_select_media"))
        self.upload_btn.config(text=self.t("btn_step1_upload"))
        self.pull_btn.config(text=self.t("btn_step3_pull"))
        self.stop_btn.config(text=self.t("btn_stop"))
        if not self.is_running:
            self.status_label.config(text=self.t("status_ready"))

        self.table_frame.config(text=self.t("sec_table"))
        self.tree.heading("idx", text=self.t("col_idx"))
        self.tree.heading("time", text=self.t("col_time"))
        self.tree.heading("filename", text=self.t("col_filename"))
        self.tree.heading("job_id", text=self.t("col_job_id"))
        self.tree.heading("status", text=self.t("col_status"))

        self.log_frame.config(text=self.t("sec_log"))
        self.btn_clear_log.config(text=self.t("btn_clear_log"))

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
            "language": self.current_lang,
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
                self.log(self.t("log_saved_cfg", path=CONFIG_FILE))
        except Exception as e:
            self.log(f"Save config.json failed: {e}")

    # ================= 现代 UI 样式配置 =================
    def _setup_styles(self):
        self.root.geometry("1040x780")
        self.root.minsize(920, 680)
        self.root.configure(bg=self.COLORS["bg_main"])

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass

        base_font = ("Segoe UI", 9)
        bold_font = ("Segoe UI", 9, "bold")
        section_font = ("Segoe UI", 10, "bold")

        style.configure(".", font=base_font, background=self.COLORS["bg_main"], foreground=self.COLORS["text_main"])
        style.configure("Card.TLabelframe", background=self.COLORS["bg_card"], borderwidth=1, relief="solid", bordercolor=self.COLORS["border"])
        style.configure("Card.TLabelframe.Label", background=self.COLORS["bg_card"], foreground=self.COLORS["primary"], font=section_font)
        style.configure("Card.TFrame", background=self.COLORS["bg_card"])
        style.configure("Card.TLabel", background=self.COLORS["bg_card"], foreground=self.COLORS["text_main"])
        style.configure("Muted.TLabel", background=self.COLORS["bg_card"], foreground=self.COLORS["text_muted"])

        # 输入框与下拉框
        style.configure("TEntry", fieldbackground="#FFFFFF", padding=(6, 4))
        style.configure("TCombobox", fieldbackground="#FFFFFF", padding=(6, 4))

        # 普通按钮
        style.configure("Secondary.TButton", background="#E2E8F0", foreground=self.COLORS["text_main"], font=base_font, padding=(10, 5), borderwidth=0)
        style.map("Secondary.TButton", background=[("active", "#CBD5E1"), ("disabled", "#F1F5F9")], foreground=[("disabled", "#94A3B8")])

        # 主操作按钮（蓝色）
        style.configure("Primary.TButton", background=self.COLORS["primary"], foreground="#FFFFFF", font=bold_font, padding=(14, 6), borderwidth=0)
        style.map("Primary.TButton", background=[("active", self.COLORS["primary_hover"]), ("disabled", "#93C5FD")])

        # 导出按钮（青绿色）
        style.configure("Accent.TButton", background=self.COLORS["accent"], foreground="#FFFFFF", font=bold_font, padding=(14, 6), borderwidth=0)
        style.map("Accent.TButton", background=[("active", self.COLORS["accent_hover"]), ("disabled", "#5EEAD4")])

        # 危险/停止按钮（红色）
        style.configure("Danger.TButton", background=self.COLORS["danger"], foreground="#FFFFFF", font=bold_font, padding=(10, 6), borderwidth=0)
        style.map("Danger.TButton", background=[("active", self.COLORS["danger_hover"]), ("disabled", "#FCA5A5")])

        # 进度条
        style.configure("Modern.Horizontal.TProgressbar", troughcolor="#E2E8F0", background=self.COLORS["primary"], thickness=10, borderwidth=0)

        # 表格样式
        style.configure("Modern.Treeview", background="#FFFFFF", foreground=self.COLORS["text_main"], fieldbackground="#FFFFFF", rowheight=26, borderwidth=0)
        style.configure("Modern.Treeview.Heading", background="#F1F5F9", foreground=self.COLORS["text_main"], font=bold_font, padding=(6, 6), relief="flat")
        style.map("Modern.Treeview", background=[("selected", "#DBEAFE")], foreground=[("selected", "#1E3A8A")])

    # ================= 界面构建 =================
    def _build_ui(self):
        # 顶部品牌与语言切换横幅
        header = tk.Frame(self.root, bg=self.COLORS["header_bg"], height=62, padx=18)
        header.pack(fill="x")
        header.pack_propagate(False)

        title_box = tk.Frame(header, bg=self.COLORS["header_bg"])
        title_box.pack(side="left", pady=10)

        self.header_title_lbl = tk.Label(
            title_box,
            text="",
            bg=self.COLORS["header_bg"],
            fg=self.COLORS["header_fg"],
            font=("Segoe UI", 12, "bold"),
        )
        self.header_title_lbl.pack(anchor="w")

        self.header_sub_lbl = tk.Label(
            title_box,
            text="",
            bg=self.COLORS["header_bg"],
            fg=self.COLORS["header_sub"],
            font=("Segoe UI", 8),
        )
        self.header_sub_lbl.pack(anchor="w")

        # 右侧语言切换器
        lang_box = tk.Frame(header, bg=self.COLORS["header_bg"])
        lang_box.pack(side="right", pady=16)

        self.lang_lbl = tk.Label(
            lang_box,
            text="",
            bg=self.COLORS["header_bg"],
            fg="#CBD5E1",
            font=("Segoe UI", 9),
        )
        self.lang_lbl.pack(side="left", padx=(0, 6))

        lang_names = [data.get("_lang_name", code) for code, data in self.available_locales.items()]
        cur_lang_name = self.available_locales.get(self.current_lang, {}).get("_lang_name", self.current_lang)
        self.lang_combo = ttk.Combobox(lang_box, values=lang_names, state="readonly", width=11)
        self.lang_combo.set(cur_lang_name)
        self.lang_combo.pack(side="left")
        self.lang_combo.bind("<<ComboboxSelected>>", self.on_language_changed)

        # 主内容容器
        body = ttk.Frame(self.root, padding=(14, 10))
        body.pack(fill="both", expand=True)

        # 卡片 1：参数配置区
        self.cfg_frame = ttk.LabelFrame(body, text="", style="Card.TLabelframe", padding=(12, 8))
        self.cfg_frame.pack(fill="x", pady=(0, 8))

        row1 = ttk.Frame(self.cfg_frame, style="Card.TFrame")
        row1.pack(fill="x", pady=4)

        self.lbl_ip = ttk.Label(row1, text="", style="Card.TLabel")
        self.lbl_ip.pack(side="left")
        self.ip_var = tk.StringVar(value=self.config["server_ip"])
        ttk.Entry(row1, textvariable=self.ip_var, width=15).pack(side="left", padx=(4, 12))

        self.lbl_port = ttk.Label(row1, text="", style="Card.TLabel")
        self.lbl_port.pack(side="left")
        self.port_var = tk.StringVar(value=self.config["server_port"])
        ttk.Entry(row1, textvariable=self.port_var, width=6).pack(side="left", padx=(4, 12))

        self.lbl_endpoint = ttk.Label(row1, text="", style="Card.TLabel")
        self.lbl_endpoint.pack(side="left")
        self.endpoint_var = tk.StringVar(value=self.config["api_endpoint"])
        self.endpoint_combo = ttk.Combobox(
            row1,
            textvariable=self.endpoint_var,
            values=self.config.get("discovered_endpoints", [self.config["api_endpoint"]]),
            width=18,
        )
        self.endpoint_combo.pack(side="left", padx=(4, 12))

        self.lbl_field = ttk.Label(row1, text="", style="Card.TLabel")
        self.lbl_field.pack(side="left")
        self.field_var = tk.StringVar(value=self.config["upload_field"])
        ttk.Entry(row1, textvariable=self.field_var, width=8).pack(side="left", padx=(4, 12))

        self.btn_webui = ttk.Button(row1, text="", style="Secondary.TButton", command=self.open_webui)
        self.btn_webui.pack(side="right", padx=(4, 0))

        self.btn_discover = ttk.Button(row1, text="", style="Secondary.TButton", command=self.discover_server_endpoints)
        self.btn_discover.pack(side="right", padx=4)

        row2 = ttk.Frame(self.cfg_frame, style="Card.TFrame")
        row2.pack(fill="x", pady=4)

        self.lbl_chunk_sec = ttk.Label(row2, text="", style="Card.TLabel")
        self.lbl_chunk_sec.pack(side="left")
        self.chunk_sec_var = tk.StringVar(value=self.config["chunk_seconds"])
        ttk.Entry(row2, textvariable=self.chunk_sec_var, width=7).pack(side="left", padx=(4, 6))

        self.lbl_chunk_hint = ttk.Label(row2, text="", style="Muted.TLabel")
        self.lbl_chunk_hint.pack(side="left", padx=(0, 16))

        self.lbl_ffmpeg = ttk.Label(row2, text="", style="Card.TLabel")
        self.lbl_ffmpeg.pack(side="left")
        self.ffmpeg_var = tk.StringVar(value=self.config["ffmpeg_path"])
        ttk.Entry(row2, textvariable=self.ffmpeg_var).pack(side="left", padx=(4, 6), fill="x", expand=True)

        self.btn_browse_ffmpeg = ttk.Button(row2, text="", style="Secondary.TButton", command=self.browse_ffmpeg)
        self.btn_browse_ffmpeg.pack(side="right")

        # 卡片 2：工作流控制区
        self.work_frame = ttk.LabelFrame(body, text="", style="Card.TLabelframe", padding=(12, 8))
        self.work_frame.pack(fill="x", pady=(0, 8))

        frow1 = ttk.Frame(self.work_frame, style="Card.TFrame")
        frow1.pack(fill="x", pady=4)

        self.lbl_target_file = ttk.Label(frow1, text="", style="Card.TLabel")
        self.lbl_target_file.pack(side="left")
        self.file_path_var = tk.StringVar()
        ttk.Entry(frow1, textvariable=self.file_path_var).pack(side="left", padx=(6, 8), fill="x", expand=True)

        self.btn_select_media = ttk.Button(frow1, text="", style="Secondary.TButton", command=self.browse_audio)
        self.btn_select_media.pack(side="right")

        frow2 = ttk.Frame(self.work_frame, style="Card.TFrame")
        frow2.pack(fill="x", pady=(8, 2))

        self.upload_btn = ttk.Button(frow2, text="", style="Primary.TButton", command=self.start_batch_upload)
        self.upload_btn.pack(side="left", padx=(0, 8))

        self.pull_btn = ttk.Button(frow2, text="", style="Accent.TButton", command=self.start_batch_pull_and_export)
        self.pull_btn.pack(side="left", padx=(0, 8))

        self.stop_btn = ttk.Button(frow2, text="", style="Danger.TButton", command=self.stop_task, state="disabled")
        self.stop_btn.pack(side="left", padx=(0, 14))

        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(frow2, variable=self.progress_var, maximum=100, style="Modern.Horizontal.TProgressbar")
        self.progress_bar.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.status_label = ttk.Label(frow2, text="", style="Card.TLabel", font=("Segoe UI", 9, "bold"), width=18, anchor="e")
        self.status_label.pack(side="right")

        # 下半部分分割容器：任务清单 + 暗色控制台日志
        paned = ttk.PanedWindow(body, orient="vertical")
        paned.pack(fill="both", expand=True)

        self.table_frame = ttk.LabelFrame(paned, text="", style="Card.TLabelframe", padding=(8, 6))
        paned.add(self.table_frame, weight=1)

        cols = ("idx", "time", "filename", "job_id", "status")
        self.tree = ttk.Treeview(self.table_frame, columns=cols, show="headings", height=7, style="Modern.Treeview")
        self.tree.tag_configure("even", background=self.COLORS["row_even"])
        self.tree.tag_configure("odd", background=self.COLORS["row_odd"])

        self.tree.column("idx", width=55, anchor="center")
        self.tree.column("time", width=95, anchor="center")
        self.tree.column("filename", width=280, anchor="w")
        self.tree.column("job_id", width=270, anchor="w")
        self.tree.column("status", width=160, anchor="center")

        tree_scroll = ttk.Scrollbar(self.table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")

        self.log_frame = ttk.LabelFrame(paned, text="", style="Card.TLabelframe", padding=(8, 6))
        paned.add(self.log_frame, weight=1)

        log_top = ttk.Frame(self.log_frame, style="Card.TFrame")
        log_top.pack(fill="x", pady=(0, 4))
        self.btn_clear_log = ttk.Button(log_top, text="", style="Secondary.TButton", command=self.clear_log)
        self.btn_clear_log.pack(side="right")

        self.log_text = scrolledtext.ScrolledText(
            self.log_frame,
            height=9,
            state="disabled",
            font=("Consolas", 9),
            bg=self.COLORS["console_bg"],
            fg=self.COLORS["console_fg"],
            insertbackground="#FFFFFF",
            relief="flat",
            padx=8,
            pady=6,
        )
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

    def clear_log(self):
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        self.log_text.configure(state="disabled")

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
        self.log(f"Opening WebUI: {url}")
        webbrowser.open(url)

    def browse_ffmpeg(self):
        path = filedialog.askopenfilename(title="Select ffmpeg.exe", filetypes=[("Executable", "*.exe"), ("All Files", "*.*")])
        if path:
            self.ffmpeg_var.set(path)
            self.save_config(silent=True)

    def browse_audio(self):
        path = filedialog.askopenfilename(
            title="Select Audio/Video",
            filetypes=[("Media Files", "*.mp3 *.wav *.m4a *.flac *.ogg *.mp4 *.mkv *.mov *.avi"), ("All Files", "*.*")]
        )
        if path:
            self.file_path_var.set(path)
            self._try_load_manifest(Path(path))

    def _try_load_manifest(self, media_path: Path):
        mf = media_path.parent / f".moss_cache_{media_path.stem}" / "jobs_manifest.json"
        if mf.is_file():
            try:
                self.jobs_manifest = json.loads(mf.read_text(encoding="utf-8"))
                self._refresh_tree()
                self.log(self.t("log_loaded_manifest", count=len(self.jobs_manifest)))
            except Exception:
                pass

    def _refresh_tree(self):
        def _update():
            for row in self.tree.get_children():
                self.tree.delete(row)
            for idx_row, item in enumerate(self.jobs_manifest):
                offset = float(item.get("offset", 0))
                m, s = divmod(int(offset), 60)
                h, m = divmod(m, 60)
                t_str = f"{h:02d}:{m:02d}:{s:02d}"
                tag = "even" if idx_row % 2 == 0 else "odd"
                self.tree.insert(
                    "", "end",
                    values=(item["index"], t_str, item["filename"], item["job_id"], item.get("status", "")),
                    tags=(tag,)
                )
        self.root.after(0, _update)

    def discover_server_endpoints(self):
        base_url = self.get_base_url()
        self.log(self.t("log_discovering", url=base_url))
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
                    self.log(self.t("log_discover_ok", routes=post_routes))
            except Exception as e:
                self.log(self.t("log_discover_fail", err=e))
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
        self.log(self.t("log_total_dur", sec=total_dur, min=total_dur / 60))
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
            messagebox.showerror(self.t("msg_err"), self.t("err_no_ffmpeg", path=ffmpeg_cmd))
            return

        media_str = self.file_path_var.get().strip()
        if not media_str or not Path(media_str).is_file():
            messagebox.showwarning(self.t("msg_warn"), self.t("err_no_file"))
            return

        try:
            chunk_sec = int(self.chunk_sec_var.get().strip())
            if chunk_sec < 10:
                raise ValueError
        except ValueError:
            messagebox.showwarning(self.t("msg_warn"), self.t("err_bad_sec"))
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
            self.set_status(self.t("status_splitting"), 5)
            self.log(self.t("log_split_start", name=media_path.name))
            chunks = self.split_audio(media_path, cache_dir, chunk_sec)
            total = len(chunks)
            self.log(self.t("log_split_done", count=total))

            for idx, (wav_path, offset_sec) in enumerate(chunks, 1):
                if not self.is_running:
                    self.set_status(self.t("status_aborted"), None)
                    break

                self.set_status(self.t("status_pushing", cur=idx, total=total), idx / total * 100)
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
                    raise RuntimeError(f"Server did not return job_id: {data}")

                self.jobs_manifest.append({
                    "index": idx,
                    "offset": offset_sec,
                    "filename": wav_path.name,
                    "job_id": str(job_id),
                    "status": self.t("status_queued"),
                })
                manifest_file.write_text(json.dumps(self.jobs_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                self._refresh_tree()
                self.log(self.t("log_pushed_item", cur=idx, total=total, name=wav_path.name, job_id=job_id))
                time.sleep(0.25)

            if self.is_running:
                self.set_status(self.t("status_all_queued"), 100)
                self.log(self.t("log_all_pushed"))
                self.root.after(0, lambda: messagebox.showinfo(
                    self.t("dlg_upload_done_title"),
                    self.t("dlg_upload_done_body", count=len(self.jobs_manifest)),
                ))

        except Exception as e:
            self.log(f"Upload error: {e}")
            self.set_status(self.t("msg_err"), None)
            self.root.after(0, lambda: messagebox.showerror(self.t("msg_err"), str(e)))
        finally:
            self.is_running = False
            self.root.after(0, lambda: self.upload_btn.config(state="normal"))
            self.root.after(0, lambda: self.pull_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))

    # ================= 第三步：从服务器批量拉取校对后的结果并合并导出 =================
    def start_batch_pull_and_export(self):
        media_str = self.file_path_var.get().strip()
        if not media_str:
            messagebox.showwarning(self.t("msg_warn"), self.t("err_no_file"))
            return

        media_path = Path(media_str)
        if not self.jobs_manifest:
            self._try_load_manifest(media_path)
        if not self.jobs_manifest:
            messagebox.showwarning(self.t("msg_warn"), self.t("err_no_manifest"))
            return

        save_path = filedialog.asksaveasfilename(
            title=self.t("dlg_save_srt"),
            initialdir=str(media_path.parent),
            initialfile=media_path.with_suffix(".srt").name,
            defaultextension=".srt",
            filetypes=[("SRT Subtitles", "*.srt")]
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
                    self.set_status(self.t("status_aborted"), None)
                    break

                job_id = item["job_id"]
                offset = float(item["offset"])
                self.set_status(self.t("status_pulling", cur=i, total=total), i / total * 100)

                st_resp = requests.get(f"{base_url}/api/jobs/{job_id}", timeout=30)
                st_resp.raise_for_status()
                st_data = st_resp.json()
                job_obj = st_data.get("job", st_data) if isinstance(st_data, dict) else {}
                status = str(job_obj.get("status", "unknown"))
                item["status"] = status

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
                    unfinished_jobs.append(f"#{item['index']} ({item['filename']}) - {status}")
                    self.log(self.t("log_unfinished_item", cur=i, total=total, name=item["filename"], status=status))
                    continue

                spk_map = self._extract_speaker_mapping(job_obj, segments)
                if spk_map:
                    self.log(self.t("log_spk_map_found", cur=i, total=total, mapping=spk_map))

                item["status"] = self.t("status_pulled_rows", rows=len(segments))
                m_off, s_off = divmod(int(offset), 60)
                h_off, m_off = divmod(m_off, 60)
                merged_txt_lines.append(f"\n=== #{item['index']} ({h_off:02d}:{m_off:02d}:{s_off:02d}) ===")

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

                self.log(self.t("log_pulled_item", cur=i, total=total, name=item["filename"], rows=len(segments)))

            manifest_file.write_text(json.dumps(self.jobs_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            self._refresh_tree()

            if unfinished_jobs:
                self.root.after(0, lambda: messagebox.showwarning(
                    self.t("dlg_partial_title"),
                    self.t("dlg_partial_body", items="\n".join(unfinished_jobs)),
                ))

            if merged_srt_blocks:
                txt_out_path = srt_out_path.with_suffix(".txt")
                srt_out_path.write_text("\n\n".join(merged_srt_blocks) + "\n", encoding="utf-8")
                txt_out_path.write_text("\n".join(merged_txt_lines).strip() + "\n", encoding="utf-8")
                self.set_status(self.t("status_export_done"), 100)
                self.log(self.t("log_export_ok", srt=srt_out_path, txt=txt_out_path))
                self.root.after(0, lambda: messagebox.showinfo(
                    self.t("dlg_export_done_title"),
                    self.t("dlg_export_done_body", count=seq_num - 1, srt=srt_out_path, txt=txt_out_path),
                ))

        except Exception as e:
            self.log(f"Pull/Export error: {e}")
            self.set_status(self.t("msg_err"), None)
            self.root.after(0, lambda: messagebox.showerror(self.t("msg_err"), str(e)))
        finally:
            self.is_running = False
            self.root.after(0, lambda: self.upload_btn.config(state="normal"))
            self.root.after(0, lambda: self.pull_btn.config(state="normal"))
            self.root.after(0, lambda: self.stop_btn.config(state="disabled"))

    def stop_task(self):
        self.is_running = False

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