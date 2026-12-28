"""
Main Graphical User Interface for Oracle Docker DB Tool.
Built with Python Tkinter and ttk, supporting multi-profile management,
asynchronous Docker/Oracle execution, live logs, Data Pump backup and restore.
"""

import os
import sys
import queue
import threading
import subprocess
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from app.config_manager import ConfigManager
from app.profile_manager import ProfileManager
from app.docker_manager import DockerManager
from app.oracle_manager import OracleManager
from app.backup_manager import BackupManager
from app.restore_manager import RestoreManager
from app.logger import logger
from app import system
from app.utils import mask_password, sanitize_windows_path, format_bytes, get_base_dir, get_resource_dir


class OracleDBToolGUI:
    """
    Main Tkinter GUI Application Window.
    """

    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("TUFU DB Tools - Oracle Docker DB Tool")
        self.root.geometry("1020x720")
        self.root.minsize(880, 620)

        # Core Managers
        self.config_mgr = ConfigManager()
        self.profile_mgr = ProfileManager(self.config_mgr)
        self.docker_mgr = DockerManager()
        self.oracle_mgr = OracleManager(self.docker_mgr)
        self.backup_mgr = BackupManager(self.docker_mgr, self.oracle_mgr, self.config_mgr)
        self.restore_mgr = RestoreManager(self.docker_mgr, self.oracle_mgr, self.config_mgr)

        # Threading / Task Management
        self.task_queue = queue.Queue()
        self.current_worker: threading.Thread = None
        self.stop_event = threading.Event()
        self.is_busy = False

        # Apply Modern Styling
        self._setup_styles()

        # Build Main Layout
        self._build_top_header()
        self._build_notebook()
        self._build_status_bar()

        # Connect Logger to GUI
        logger.subscribe(self._on_log_received)
        self.profile_mgr.register_change_listener(self._on_profile_changed)

        # Initial UI Populate
        self._load_active_profile_into_ui()
        self._process_task_queue()

        # Trigger background status refresh on launch
        self.root.after(500, self._async_refresh_status)

    # =========================================================================
    # STYLING & THEMING
    # =========================================================================
    def _setup_styles(self):
        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass

        # Color Palette
        self.bg_color = "#f4f6f9"
        self.card_bg = "#ffffff"
        self.primary_color = "#1e5bb8"
        self.success_color = "#28a745"
        self.warning_color = "#fd7e14"
        self.danger_color = "#dc3545"
        self.text_color = "#212529"
        self.border_color = "#ced4da"

        self.root.configure(bg=self.bg_color)

        # Style Configurations
        self.style.configure(".", font=("Segoe UI", 9), background=self.bg_color, foreground=self.text_color)
        self.style.configure("TFrame", background=self.bg_color)
        self.style.configure("Card.TFrame", background=self.card_bg, relief="solid", borderwidth=1)
        self.style.configure("TNotebook", background=self.bg_color, borderwidth=0)
        self.style.configure("TNotebook.Tab", font=("Segoe UI", 10, "bold"), padding=[16, 8])
        self.style.map("TNotebook.Tab",
                       background=[("selected", "#ffffff"), ("active", "#e9ecef")],
                       foreground=[("selected", self.primary_color), ("active", self.text_color)])

        self.style.configure("Header.TLabel", font=("Segoe UI", 14, "bold"), background=self.bg_color, foreground="#0d2b5c")
        self.style.configure("SubHeader.TLabel", font=("Segoe UI", 9), background=self.bg_color, foreground="#6c757d")
        self.style.configure("CardTitle.TLabel", font=("Segoe UI", 10, "bold"), background=self.card_bg, foreground="#343a40")
        self.style.configure("CardVal.TLabel", font=("Segoe UI", 11, "bold"), background=self.card_bg, foreground="#1e5bb8")
        self.style.configure("StatusBadge.TLabel", font=("Segoe UI", 9, "bold"), padding=[8, 3])

        # Buttons
        self.style.configure("Primary.TButton", font=("Segoe UI", 9, "bold"), padding=[10, 5])
        self.style.configure("Accent.TButton", font=("Segoe UI", 10, "bold"), padding=[14, 8])
        self.style.configure("Danger.TButton", font=("Segoe UI", 9, "bold"), padding=[8, 4])

        # Treeview
        self.style.configure("Treeview", font=("Segoe UI", 9), rowheight=24)
        self.style.configure("Treeview.Heading", font=("Segoe UI", 9, "bold"))

    # =========================================================================
    # TOP HEADER & PROFILE SELECTOR
    # =========================================================================
    def _build_top_header(self):
        header_frame = ttk.Frame(self.root, padding="12 10 12 6")
        header_frame.pack(fill="x", side="top")

        # Logo
        logo_path = get_resource_dir() / "assets" / "image" / "TUFU-DB-Tools-64.png"
        if logo_path.exists():
            try:
                self.logo_img = tk.PhotoImage(file=str(logo_path))  # keep a reference
                ttk.Label(header_frame, image=self.logo_img).pack(side="left", padx=(0, 10))
            except Exception:
                pass

        # Title & Subtitle
        title_box = ttk.Frame(header_frame)
        title_box.pack(side="left", fill="y")
        ttk.Label(title_box, text="TUFU DB Tools", style="Header.TLabel").pack(anchor="w")
        ttk.Label(title_box, text="Orchestrate Oracle Database operations inside Docker seamlessly", style="SubHeader.TLabel").pack(anchor="w")

        # Profile Selector Bar
        profile_box = ttk.Frame(header_frame)
        profile_box.pack(side="right", fill="y")

        ttk.Label(profile_box, text="Active Profile: ", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 5))
        
        self.profile_var = tk.StringVar()
        self.profile_combo = ttk.Combobox(profile_box, textvariable=self.profile_var, state="readonly", width=22)
        self.profile_combo.pack(side="left", padx=5)
        self.profile_combo.bind("<<ComboboxSelected>>", self._on_profile_selected)

        ttk.Button(profile_box, text="➕ New", command=self._on_new_profile_dialog).pack(side="left", padx=3)
        ttk.Button(profile_box, text="💾 Save", command=self._on_quick_save_profile).pack(side="left", padx=3)
        ttk.Button(profile_box, text="🗑 Delete", command=self._on_delete_active_profile).pack(side="left", padx=3)

    # =========================================================================
    # NOTEBOOK & TABS
    # =========================================================================
    def _build_notebook(self):
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=(0, 6))

        # 6 Main Tabs
        self.tab_dashboard = ttk.Frame(self.notebook, padding="10")
        self.tab_backup = ttk.Frame(self.notebook, padding="10")
        self.tab_restore = ttk.Frame(self.notebook, padding="10")
        self.tab_profiles = ttk.Frame(self.notebook, padding="10")
        self.tab_settings = ttk.Frame(self.notebook, padding="10")
        self.tab_logs = ttk.Frame(self.notebook, padding="10")

        self.notebook.add(self.tab_dashboard, text=" 📊 Dashboard ")
        self.notebook.add(self.tab_backup, text=" 💾 Backup Database ")
        self.notebook.add(self.tab_restore, text=" 🔄 Restore Database ")
        self.notebook.add(self.tab_profiles, text=" 🗂 Profiles ")
        self.notebook.add(self.tab_settings, text=" ⚙ Settings ")
        self.notebook.add(self.tab_logs, text=" 📜 Logs & Output ")

        self._build_dashboard_tab()
        self._build_backup_tab()
        self._build_restore_tab()
        self._build_profiles_tab()
        self._build_settings_tab()
        self._build_logs_tab()

    # =========================================================================
    # TAB 1: DASHBOARD
    # =========================================================================
    def _build_dashboard_tab(self):
        # Top Status Cards Frame
        cards_frame = ttk.Frame(self.tab_dashboard)
        cards_frame.pack(fill="x", pady=(0, 10))

        # 1. Docker Card
        c1 = ttk.Frame(cards_frame, style="Card.TFrame", padding="10")
        c1.pack(side="left", fill="both", expand=True, padx=4)
        ttk.Label(c1, text="DOCKER ENGINE", style="CardTitle.TLabel").pack(anchor="w")
        self.lbl_card_docker = ttk.Label(c1, text="CHECKING...", style="CardVal.TLabel")
        self.lbl_card_docker.pack(anchor="w", pady=4)
        self.lbl_card_docker_detail = ttk.Label(c1, text="Status checking", style="SubHeader.TLabel")
        self.lbl_card_docker_detail.pack(anchor="w")

        # 2. Container Card
        c2 = ttk.Frame(cards_frame, style="Card.TFrame", padding="10")
        c2.pack(side="left", fill="both", expand=True, padx=4)
        ttk.Label(c2, text="CONTAINER STATUS", style="CardTitle.TLabel").pack(anchor="w")
        self.lbl_card_container = ttk.Label(c2, text="oracle12c", style="CardVal.TLabel")
        self.lbl_card_container.pack(anchor="w", pady=4)
        self.lbl_card_container_detail = ttk.Label(c2, text="Status checking", style="SubHeader.TLabel")
        self.lbl_card_container_detail.pack(anchor="w")

        # 3. Oracle DB Card
        c3 = ttk.Frame(cards_frame, style="Card.TFrame", padding="10")
        c3.pack(side="left", fill="both", expand=True, padx=4)
        ttk.Label(c3, text="ORACLE DATABASE", style="CardTitle.TLabel").pack(anchor="w")
        self.lbl_card_oracle = ttk.Label(c3, text="CHECKING...", style="CardVal.TLabel")
        self.lbl_card_oracle.pack(anchor="w", pady=4)
        self.lbl_card_oracle_detail = ttk.Label(c3, text="Service checking", style="SubHeader.TLabel")
        self.lbl_card_oracle_detail.pack(anchor="w")

        # 4. History Card
        c4 = ttk.Frame(cards_frame, style="Card.TFrame", padding="10")
        c4.pack(side="left", fill="both", expand=True, padx=4)
        ttk.Label(c4, text="DATA PUMP ACTIVITY", style="CardTitle.TLabel").pack(anchor="w")
        self.lbl_card_last_backup = ttk.Label(c4, text="Backup: -", font=("Segoe UI", 9, "bold"), background=self.card_bg)
        self.lbl_card_last_backup.pack(anchor="w", pady=(4, 2))
        self.lbl_card_last_restore = ttk.Label(c4, text="Restore: -", font=("Segoe UI", 9, "bold"), background=self.card_bg)
        self.lbl_card_last_restore.pack(anchor="w")

        # Action Buttons Toolbar
        action_bar = ttk.Frame(self.tab_dashboard, padding="0 5 0 10")
        action_bar.pack(fill="x")
        ttk.Button(action_bar, text="🔄 Refresh All Status", style="Primary.TButton", command=self._async_refresh_status).pack(side="left", padx=4)
        ttk.Button(action_bar, text="🐳 Test Docker", command=self._async_test_docker).pack(side="left", padx=4)
        ttk.Button(action_bar, text="🏛 Test Oracle", command=self._async_test_oracle).pack(side="left", padx=4)
        ttk.Button(action_bar, text="📁 Check Mount Mapping", command=self._async_check_mount).pack(side="left", padx=4)
        ttk.Button(action_bar, text="📂 Open DMP Folder", command=self._open_windows_dump_folder).pack(side="left", padx=4)

        # Overview Details Box
        detail_frame = ttk.LabelFrame(self.tab_dashboard, text=" Active Configuration Summary ", padding="10")
        detail_frame.pack(fill="both", expand=True, pady=5)

        self.overview_text = tk.Text(detail_frame, height=10, bg="#ffffff", fg="#212529", font=("Consolas", 10), wrap="word", relief="solid", borderwidth=1)
        self.overview_text.pack(fill="both", expand=True)
        self.overview_text.config(state="disabled")

    # =========================================================================
    # TAB 2: BACKUP DATABASE
    # =========================================================================
    def _build_backup_tab(self):
        # Options Frame
        opt_frame = ttk.LabelFrame(self.tab_backup, text=" Backup Configuration ", padding="12")
        opt_frame.pack(fill="x", pady=(0, 10))

        # Mode Selection
        self.backup_mode_var = tk.StringVar(value="FULL")
        row1 = ttk.Frame(opt_frame)
        row1.pack(fill="x", pady=4)
        ttk.Label(row1, text="Backup Mode:", font=("Segoe UI", 9, "bold"), width=16).pack(side="left")
        ttk.Radiobutton(row1, text="Full Database (FULL=YES)", variable=self.backup_mode_var, value="FULL", command=self._on_backup_mode_change).pack(side="left", padx=10)
        ttk.Radiobutton(row1, text="Specific Schema(s)", variable=self.backup_mode_var, value="SCHEMA", command=self._on_backup_mode_change).pack(side="left", padx=10)
        ttk.Radiobutton(row1, text="Specific Table(s)", variable=self.backup_mode_var, value="TABLES", command=self._on_backup_mode_change).pack(side="left", padx=10)

        # Custom Target (Schema or Table names)
        row2 = ttk.Frame(opt_frame)
        row2.pack(fill="x", pady=4)
        self.lbl_backup_target = ttk.Label(row2, text="Target Names:", width=16)
        self.lbl_backup_target.pack(side="left")
        self.backup_target_var = tk.StringVar()
        self.entry_backup_target = ttk.Entry(row2, textvariable=self.backup_target_var, state="disabled", width=40)
        self.entry_backup_target.pack(side="left", padx=5)
        ttk.Label(row2, text="(Comma-separated e.g. HR,SCOTT or HR.EMPLOYEES)", style="SubHeader.TLabel").pack(side="left", padx=5)

        # Custom Prefix
        row3 = ttk.Frame(opt_frame)
        row3.pack(fill="x", pady=4)
        ttk.Label(row3, text="Filename Prefix:", width=16).pack(side="left")
        self.backup_prefix_var = tk.StringVar(value="ORACLE_BACKUP")
        ttk.Entry(row3, textvariable=self.backup_prefix_var, width=25).pack(side="left", padx=5)
        ttk.Label(row3, text="Generated format: <PREFIX>_YYYYMMDD_HHMMSS.DMP", style="SubHeader.TLabel").pack(side="left", padx=5)

        # Row 4: Compression
        row4 = ttk.Frame(opt_frame)
        row4.pack(fill="x", pady=4)
        ttk.Label(row4, text="Compression:", width=16, font=("Segoe UI", 9, "bold")).pack(side="left")
        self.chk_backup_compress = tk.BooleanVar(value=True)
        self.chk_comp_btn = ttk.Checkbutton(
            row4,
            text="🗜️ Enable Compression (Reduces large backup size by ~85%)",
            variable=self.chk_backup_compress,
            command=self._on_backup_compress_toggle
        )
        self.chk_comp_btn.pack(side="left", padx=5)

        self.backup_compress_type_var = tk.StringVar(value="GZIP (.dmp.gz) - High Compression (Recommended)")
        self.cb_backup_compress = ttk.Combobox(
            row4,
            textvariable=self.backup_compress_type_var,
            values=[
                "GZIP (.dmp.gz) - High Compression (Recommended)",
                "ZIP (.zip Archive)",
                "Oracle Native (COMPRESSION=METADATA_ONLY - SE/EE)",
                "Oracle Native (COMPRESSION=ALL - Enterprise Edition Only)"
            ],
            state="readonly",
            width=52
        )
        self.cb_backup_compress.pack(side="left", padx=5)


        # Trigger Bar
        exec_bar = ttk.Frame(self.tab_backup, padding="0 5 0 5")
        exec_bar.pack(fill="x")
        self.btn_start_backup = ttk.Button(exec_bar, text="🚀 START DATABASE BACKUP", style="Accent.TButton", command=self._async_start_backup)
        self.btn_start_backup.pack(side="left", padx=4)
        ttk.Button(exec_bar, text="📂 Open DMP Folder", command=self._open_windows_dump_folder).pack(side="left", padx=4)

        # Live Progress
        self.backup_prog_frame = ttk.Frame(self.tab_backup, padding="0 5")
        self.backup_prog_frame.pack(fill="x")
        self.lbl_backup_status = ttk.Label(self.backup_prog_frame, text="Ready to backup.", font=("Segoe UI", 9, "bold"))
        self.lbl_backup_status.pack(anchor="w")
        self.backup_prog_bar = ttk.Progressbar(self.backup_prog_frame, mode="determinate")
        self.backup_prog_bar.pack(fill="x", pady=4)

        # Existing Backups Table
        recent_frame = ttk.LabelFrame(self.tab_backup, text=" Existing Backups in Dump Folder ", padding="6")
        recent_frame.pack(fill="both", expand=True, pady=5)

        cols = ("filename", "size", "modified", "path")
        self.backup_tree = ttk.Treeview(recent_frame, columns=cols, show="headings", height=6)
        self.backup_tree.heading("filename", text="Dump Filename")
        self.backup_tree.heading("size", text="File Size")
        self.backup_tree.heading("modified", text="Date Modified")
        self.backup_tree.heading("path", text="Full Path")

        self.backup_tree.column("filename", width=260)
        self.backup_tree.column("size", width=100, anchor="e")
        self.backup_tree.column("modified", width=160)
        self.backup_tree.column("path", width=350)

        tree_scroll = ttk.Scrollbar(recent_frame, orient="vertical", command=self.backup_tree.yview)
        self.backup_tree.configure(yscrollcommand=tree_scroll.set)
        self.backup_tree.pack(side="left", fill="both", expand=True)
        tree_scroll.pack(side="right", fill="y")

    def _on_backup_mode_change(self):
        mode = self.backup_mode_var.get()
        if mode == "FULL":
            self.entry_backup_target.config(state="disabled")
        else:
            self.entry_backup_target.config(state="normal")

    def _on_backup_compress_toggle(self):
        if self.chk_backup_compress.get():
            self.cb_backup_compress.config(state="readonly")
        else:
            self.cb_backup_compress.config(state="disabled")

    # =========================================================================
    # TAB 3: RESTORE DATABASE
    # =========================================================================
    def _build_restore_tab(self):
        # DMP File Selection Section
        dmp_frame = ttk.LabelFrame(self.tab_restore, text=" 1. Select DMP File to Restore ", padding="8")
        dmp_frame.pack(fill="both", expand=True, pady=(0, 8))

        dmp_toolbar = ttk.Frame(dmp_frame)
        dmp_toolbar.pack(fill="x", pady=(0, 4))
        ttk.Button(dmp_toolbar, text="🔄 Refresh DMP List", command=self._refresh_dmp_files).pack(side="left", padx=2)
        ttk.Button(dmp_toolbar, text="📂 Open DMP Folder", command=self._open_windows_dump_folder).pack(side="left", padx=2)
        
        ttk.Label(dmp_toolbar, text="Filter:").pack(side="left", padx=(15, 5))
        self.dmp_filter_var = tk.StringVar()
        self.dmp_filter_var.trace_add("write", lambda *args: self._filter_dmp_list())
        ttk.Entry(dmp_toolbar, textvariable=self.dmp_filter_var, width=20).pack(side="left")

        # Treeview for DMP files
        dmp_tree_box = ttk.Frame(dmp_frame)
        dmp_tree_box.pack(fill="both", expand=True)

        cols = ("filename", "size", "modified", "path")
        self.restore_dmp_tree = ttk.Treeview(dmp_tree_box, columns=cols, show="headings", height=5)
        self.restore_dmp_tree.heading("filename", text="DMP Filename")
        self.restore_dmp_tree.heading("size", text="Size")
        self.restore_dmp_tree.heading("modified", text="Date Modified")
        self.restore_dmp_tree.heading("path", text="Full Path")

        self.restore_dmp_tree.column("filename", width=280)
        self.restore_dmp_tree.column("size", width=100, anchor="e")
        self.restore_dmp_tree.column("modified", width=160)
        self.restore_dmp_tree.column("path", width=320)

        dmp_scroll = ttk.Scrollbar(dmp_tree_box, orient="vertical", command=self.restore_dmp_tree.yview)
        self.restore_dmp_tree.configure(yscrollcommand=dmp_scroll.set)
        self.restore_dmp_tree.pack(side="left", fill="both", expand=True)
        dmp_scroll.pack(side="right", fill="y")
        self.restore_dmp_tree.bind("<<TreeviewSelect>>", self._on_dmp_selected)

        # Selected File Label + schemas contained in the dump
        sel_row = ttk.Frame(dmp_frame)
        sel_row.pack(fill="x", pady=(4, 0))
        self.lbl_selected_dmp = ttk.Label(sel_row, text="Selected: None", font=("Segoe UI", 9, "bold"), foreground=self.primary_color)
        self.lbl_selected_dmp.pack(side="left")
        self.btn_detect_schemas = ttk.Button(sel_row, text="🔎 Detect Schemas in Dump", command=self._detect_selected_dmp_schemas)
        self.btn_detect_schemas.pack(side="right", padx=2)
        self.lbl_dump_schemas = ttk.Label(sel_row, text="Schemas in dump: (not checked)", style="SubHeader.TLabel")
        self.lbl_dump_schemas.pack(side="right", padx=8)
        # filename -> list of schemas (or None if detection failed)
        self.dump_schema_cache = {}

        # Restore Options Section
        opt_box = ttk.LabelFrame(self.tab_restore, text=" 2. Data Pump Restore Options ", padding="8")
        opt_box.pack(fill="x", pady=(0, 8))

        # Restore Mode
        r1 = ttk.Frame(opt_box)
        r1.pack(fill="x", pady=2)
        ttk.Label(r1, text="Restore Mode:", font=("Segoe UI", 9, "bold"), width=18).pack(side="left")
        self.restore_mode_var = tk.StringVar(value="FULL")
        ttk.Radiobutton(r1, text="Full Database", variable=self.restore_mode_var, value="FULL", command=self._on_restore_mode_change).pack(side="left", padx=8)
        ttk.Radiobutton(r1, text="Schema(s)", variable=self.restore_mode_var, value="SCHEMA", command=self._on_restore_mode_change).pack(side="left", padx=8)
        ttk.Radiobutton(r1, text="Table(s)", variable=self.restore_mode_var, value="TABLES", command=self._on_restore_mode_change).pack(side="left", padx=8)

        # Schema/Tables Entry
        r2 = ttk.Frame(opt_box)
        r2.pack(fill="x", pady=2)
        ttk.Label(r2, text="Schemas / Tables:", width=18).pack(side="left")
        self.restore_target_var = tk.StringVar()
        self.entry_restore_target = ttk.Entry(r2, textvariable=self.restore_target_var, state="disabled", width=35)
        self.entry_restore_target.pack(side="left", padx=5)

        # Remap Schema
        r3 = ttk.Frame(opt_box)
        r3.pack(fill="x", pady=3)
        ttk.Label(r3, text="Remap Schema:", width=18, font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Label(r3, text="Old:").pack(side="left")
        self.remap_schema_old_var = tk.StringVar()
        ttk.Entry(r3, textvariable=self.remap_schema_old_var, width=16).pack(side="left", padx=(3, 6))
        ttk.Label(r3, text="➔   New:").pack(side="left")
        self.remap_schema_new_var = tk.StringVar()
        ttk.Entry(r3, textvariable=self.remap_schema_new_var, width=16).pack(side="left", padx=(3, 8))
        ttk.Label(r3, text="(e.g. Old: CON_SYSTEM  ➔  New: VBANX)", style="SubHeader.TLabel").pack(side="left")

        # Remap Tablespace
        r4 = ttk.Frame(opt_box)
        r4.pack(fill="x", pady=3)
        ttk.Label(r4, text="Remap Tablespace:", width=18, font=("Segoe UI", 9, "bold")).pack(side="left")
        ttk.Label(r4, text="Old:").pack(side="left")
        self.remap_tbs_old_var = tk.StringVar()
        ttk.Entry(r4, textvariable=self.remap_tbs_old_var, width=16).pack(side="left", padx=(3, 6))
        ttk.Label(r4, text="➔   New:").pack(side="left")
        self.remap_tbs_new_var = tk.StringVar()
        ttk.Entry(r4, textvariable=self.remap_tbs_new_var, width=16).pack(side="left", padx=(3, 8))
        ttk.Label(r4, text="(e.g. Old: DATA_TBS  ➔  New: USERS)", style="SubHeader.TLabel").pack(side="left")

        # Extra options (drop / existing-table handling is chosen in the confirmation dialog)
        r5 = ttk.Frame(opt_box)
        r5.pack(fill="x", pady=2)
        ttk.Label(r5, text="Options:", width=18).pack(side="left")
        self.chk_disable_const = tk.BooleanVar(value=False)
        ttk.Checkbutton(r5, text="Disable Constraints", variable=self.chk_disable_const).pack(side="left", padx=(5, 10))
        self.chk_skip_stats = tk.BooleanVar(value=True)
        ttk.Checkbutton(r5, text="Skip Statistics", variable=self.chk_skip_stats).pack(side="left", padx=5)
        ttk.Label(r5, text="(Drop / Replace / Append is chosen when you press Restore)", style="SubHeader.TLabel").pack(side="left", padx=10)

        # Execute Restore Section
        exec_box = ttk.Frame(self.tab_restore, padding="0 4")
        exec_box.pack(fill="x")
        self.btn_restore = ttk.Button(exec_box, text="⚡ RESTORE DATABASE", style="Accent.TButton", command=self._confirm_and_restore)
        self.btn_restore.pack(side="left", padx=4)
        ttk.Button(exec_box, text="🔍 Validate Dump", command=self._validate_selected_dmp).pack(side="left", padx=4)
        ttk.Button(exec_box, text="📤 Send to Container...", command=self._on_send_file_to_docker).pack(side="left", padx=4)
        ttk.Button(exec_box, text="🗑 Drop Schema...", command=self._on_drop_schema_dialog).pack(side="left", padx=4)

        # Progress
        self.lbl_restore_status = ttk.Label(self.tab_restore, text="Select a DMP file to restore.", font=("Segoe UI", 9, "bold"))
        self.lbl_restore_status.pack(anchor="w", pady=(4, 0))
        self.restore_prog_bar = ttk.Progressbar(self.tab_restore, mode="determinate")
        self.restore_prog_bar.pack(fill="x", pady=2)

    def _on_restore_mode_change(self):
        mode = self.restore_mode_var.get()
        if mode == "FULL":
            self.entry_restore_target.config(state="disabled")
        else:
            self.entry_restore_target.config(state="normal")

    def _on_dmp_selected(self, event):
        selected = self.restore_dmp_tree.selection()
        if selected:
            item = self.restore_dmp_tree.item(selected[0])
            dmp_name = item["values"][0]
            size_str = item["values"][1]
            self.lbl_selected_dmp.config(text=f"Selected: {dmp_name} ({size_str})")
            # File names often don't match the schema inside, so nothing is guessed
            # from the name: show what was detected for this file, if anything.
            self._show_dump_schemas(dmp_name)
        else:
            self.lbl_selected_dmp.config(text="Selected: None")
            self.lbl_dump_schemas.config(text="Schemas in dump: (not checked)")

    # ---- Dump schema detection ------------------------------------------------
    @staticmethod
    def _is_plain_dmp(name: str) -> bool:
        return str(name).lower().endswith(".dmp")

    def _show_dump_schemas(self, dmp_name: str):
        if dmp_name not in self.dump_schema_cache:
            text = "Schemas in dump: (not checked)" if self._is_plain_dmp(dmp_name) else "Schemas in dump: (checked during restore)"
        elif self.dump_schema_cache[dmp_name] is None:
            text = "Schemas in dump: (could not read)"
        else:
            text = f"Schemas in dump: {', '.join(self.dump_schema_cache[dmp_name])}"
        self.lbl_dump_schemas.config(text=text)

    def _selected_dmp_name(self):
        selected = self.restore_dmp_tree.selection()
        if not selected:
            return None
        return str(self.restore_dmp_tree.item(selected[0])["values"][0])

    def _start_schema_detection(self, dmp_name: str, on_done=None):
        """Run schema detection in the background; on_done() runs on the UI thread afterwards."""
        prof = self.profile_mgr.get_active_profile_data()
        self.set_busy(True, f"Reading schemas from {dmp_name}...")
        self.lbl_dump_schemas.config(text="Schemas in dump: checking...")

        def _worker():
            try:
                schemas = self.restore_mgr.detect_dump_schemas(prof, dmp_name)
            except Exception as e:
                logger.error(f"Schema detection error: {e}")
                schemas = None

            def _finish():
                self.dump_schema_cache[dmp_name] = schemas
                self.set_busy(False, "Schema detection finished.")
                if self._selected_dmp_name() == dmp_name:
                    self._show_dump_schemas(dmp_name)
                if on_done:
                    on_done()

            self._run_on_ui(_finish)

        threading.Thread(target=_worker, daemon=True).start()

    def _detect_selected_dmp_schemas(self):
        dmp_name = self._selected_dmp_name()
        if not dmp_name:
            messagebox.showwarning("Selection", "Please select a DMP file from the list first.", parent=self.root)
            return
        if not self._is_plain_dmp(dmp_name):
            messagebox.showinfo(
                "Compressed Dump",
                "Schemas inside .gz / .zip archives are checked automatically when the restore starts.",
                parent=self.root,
            )
            return
        if self.is_busy:
            return

        def _after():
            schemas = self.dump_schema_cache.get(dmp_name)
            if not schemas:
                messagebox.showerror(
                    "Detect Schemas",
                    "Could not read the schema list from this dump. See the Logs tab for details.",
                    parent=self.root,
                )
                return
            self._offer_old_schema(dmp_name, schemas)

        self._start_schema_detection(dmp_name, _after)

    def _offer_old_schema(self, dmp_name: str, schemas):
        """Fill 'Old Schema' with the dump's schema when that is unambiguous."""
        current_old = self.remap_schema_old_var.get().strip().upper()
        if len(schemas) == 1 and current_old != schemas[0]:
            if not current_old or messagebox.askyesno(
                "Schema in Dump",
                f"'{dmp_name}' contains schema {schemas[0]}.\n\n"
                f"Old Schema is currently '{current_old}'. Replace it with {schemas[0]}?",
                parent=self.root,
            ):
                self.remap_schema_old_var.set(schemas[0])
        elif len(schemas) > 1:
            messagebox.showinfo(
                "Schemas in Dump",
                f"'{dmp_name}' contains {len(schemas)} schemas:\n\n{', '.join(schemas)}",
                parent=self.root,
            )

    def _affected_schemas(self, mode: str, requested: str, remap: str, dmp_name: str):
        """Schemas in the database that the restore will write to (mirrors RestoreManager)."""
        pairs = []
        for pair in (remap or "").split(","):
            if ":" in pair:
                src, tgt = (p.strip().upper() for p in pair.split(":", 1))
                if src and tgt:
                    pairs.append((src, tgt))
        req = [s.strip().upper() for s in (requested or "").split(",") if s.strip()]
        if mode == "SCHEMA" and req:
            sources = req
        elif pairs:
            sources = [s for s, _ in pairs]
        else:
            sources = list(self.dump_schema_cache.get(dmp_name) or [])
        mapping = dict(pairs)
        result = []
        for s in sources:
            t = mapping.get(s, s)
            if t not in result:
                result.append(t)
        return result

    # =========================================================================
    # TAB 4: PROFILES
    # =========================================================================
    def _build_profiles_tab(self):
        # Profiles List Frame (Left) & Profile Editor (Right)
        paned = ttk.PanedWindow(self.tab_profiles, orient="horizontal")
        paned.pack(fill="both", expand=True)

        # Left: Profiles List
        left_frame = ttk.LabelFrame(paned, text=" Configured Profiles ", padding="8")
        paned.add(left_frame, weight=1)

        self.prof_tree = ttk.Treeview(left_frame, columns=("name", "container", "service"), show="headings", height=12)
        self.prof_tree.heading("name", text="Profile Name")
        self.prof_tree.heading("container", text="Container")
        self.prof_tree.heading("service", text="Service")
        self.prof_tree.column("name", width=140)
        self.prof_tree.column("container", width=100)
        self.prof_tree.column("service", width=80)

        self.prof_tree.pack(fill="both", expand=True, pady=4)
        self.prof_tree.bind("<<TreeviewSelect>>", self._on_profile_tree_selected)

        btn_box = ttk.Frame(left_frame)
        btn_box.pack(fill="x", pady=4)
        ttk.Button(btn_box, text="➕ New", command=self._on_new_profile_dialog).pack(side="left", padx=2, fill="x", expand=True)
        ttk.Button(btn_box, text="📋 Clone", command=self._on_clone_profile_dialog).pack(side="left", padx=2, fill="x", expand=True)
        ttk.Button(btn_box, text="🗑 Delete", command=self._on_delete_active_profile).pack(side="left", padx=2, fill="x", expand=True)
        ttk.Button(btn_box, text="✔ Set Active", command=self._on_set_active_from_tree).pack(side="left", padx=2, fill="x", expand=True)

        # Right: Profile Form
        right_frame = ttk.LabelFrame(paned, text=" Edit Profile Settings ", padding="12")
        paned.add(right_frame, weight=2)

        self._build_profile_form_fields(right_frame)

    def _build_profile_form_fields(self, parent):
        # Name
        r0 = ttk.Frame(parent)
        r0.pack(fill="x", pady=3)
        ttk.Label(r0, text="Profile Name:", width=18, font=("Segoe UI", 9, "bold")).pack(side="left")
        self.form_prof_name = tk.StringVar()
        ttk.Entry(r0, textvariable=self.form_prof_name, width=32).pack(side="left", padx=5)

        # Container
        r1 = ttk.Frame(parent)
        r1.pack(fill="x", pady=3)
        ttk.Label(r1, text="Docker Container:", width=18).pack(side="left")
        self.form_container = tk.StringVar()
        ttk.Entry(r1, textvariable=self.form_container, width=32).pack(side="left", padx=5)

        # Service
        r2 = ttk.Frame(parent)
        r2.pack(fill="x", pady=3)
        ttk.Label(r2, text="Oracle Service/SID:", width=18).pack(side="left")
        self.form_service = tk.StringVar()
        ttk.Entry(r2, textvariable=self.form_service, width=32).pack(side="left", padx=5)

        # Username
        r3 = ttk.Frame(parent)
        r3.pack(fill="x", pady=3)
        ttk.Label(r3, text="Oracle Username:", width=18).pack(side="left")
        self.form_username = tk.StringVar()
        ttk.Entry(r3, textvariable=self.form_username, width=32).pack(side="left", padx=5)

        # Password
        r4 = ttk.Frame(parent)
        r4.pack(fill="x", pady=3)
        ttk.Label(r4, text="Oracle Password:", width=18).pack(side="left")
        self.form_password = tk.StringVar()
        self.entry_password = ttk.Entry(r4, textvariable=self.form_password, show="*", width=32)
        self.entry_password.pack(side="left", padx=5)
        self.show_pwd_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(r4, text="Show", variable=self.show_pwd_var, command=self._toggle_password_visibility).pack(side="left")

        # Port
        r5 = ttk.Frame(parent)
        r5.pack(fill="x", pady=3)
        ttk.Label(r5, text="Oracle Port:", width=18).pack(side="left")
        self.form_port = tk.StringVar()
        ttk.Entry(r5, textvariable=self.form_port, width=15).pack(side="left", padx=5)

        # Windows Dump Path
        r6 = ttk.Frame(parent)
        r6.pack(fill="x", pady=3)
        ttk.Label(r6, text="Windows Dump Folder:", width=18).pack(side="left")
        self.form_win_dump = tk.StringVar()
        ttk.Entry(r6, textvariable=self.form_win_dump, width=32).pack(side="left", padx=5)
        ttk.Button(r6, text="Browse...", command=self._browse_windows_dump_folder).pack(side="left")

        # Container Dump Path
        r7 = ttk.Frame(parent)
        r7.pack(fill="x", pady=3)
        ttk.Label(r7, text="Container Dump Folder:", width=18).pack(side="left")
        self.form_ctr_dump = tk.StringVar()
        ttk.Entry(r7, textvariable=self.form_ctr_dump, width=32).pack(side="left", padx=5)
        ttk.Button(r7, text="🔎 Auto-detect", command=self._autodetect_dump_paths).pack(side="left")
        ttk.Label(
            parent,
            text="Tip: map a Windows folder into the container (docker run -v \"C:\\OracleDump:/opt/oracle/dpdump\"),\n"
                 "then click Auto-detect. Both folders are also detected automatically when they are left empty.",
            style="SubHeader.TLabel",
        ).pack(anchor="w", pady=(0, 3))

        # Docker CLI Path
        r8 = ttk.Frame(parent)
        r8.pack(fill="x", pady=3)
        ttk.Label(r8, text="Docker Executable:", width=18).pack(side="left")
        self.form_docker_path = tk.StringVar(value="docker")
        ttk.Entry(r8, textvariable=self.form_docker_path, width=32).pack(side="left", padx=5)

        # Save Button
        save_box = ttk.Frame(parent, padding="0 10 0 0")
        save_box.pack(fill="x")
        ttk.Button(save_box, text="💾 Save Profile Changes", style="Primary.TButton", command=self._save_profile_form).pack(side="left", padx=4)
        ttk.Button(save_box, text="🔍 Test Connection", command=self._async_test_oracle).pack(side="left", padx=4)
        ttk.Button(save_box, text="📁 Check Mount", command=self._async_check_mount).pack(side="left", padx=4)

    def _toggle_password_visibility(self):
        if self.show_pwd_var.get():
            self.entry_password.config(show="")
        else:
            self.entry_password.config(show="*")

    # =========================================================================
    # TAB 5: SETTINGS
    # =========================================================================
    def _build_settings_tab(self):
        settings_frame = ttk.LabelFrame(self.tab_settings, text=" Active Profile Settings & Preferences ", padding="16")
        settings_frame.pack(fill="both", expand=True)

        ttk.Label(settings_frame, text="Configure connection parameters for the current active profile.", style="SubHeader.TLabel").pack(anchor="w", pady=(0, 10))
        self._build_profile_form_fields(settings_frame)

    # =========================================================================
    # TAB 6: LOGS
    # =========================================================================
    def _build_logs_tab(self):
        # Toolbar
        log_bar = ttk.Frame(self.tab_logs)
        log_bar.pack(fill="x", pady=(0, 6))

        ttk.Button(log_bar, text="🧹 Clear Logs", command=self._clear_logs).pack(side="left", padx=3)
        ttk.Button(log_bar, text="💾 Save Log As...", command=self._save_log_file).pack(side="left", padx=3)
        ttk.Button(log_bar, text="📂 Open Log Folder", command=self._open_log_folder).pack(side="left", padx=3)

        ttk.Label(log_bar, text="Filter:").pack(side="left", padx=(20, 5))
        self.log_filter_var = tk.StringVar()
        self.log_filter_var.trace_add("write", lambda *args: self._filter_logs())
        ttk.Entry(log_bar, textvariable=self.log_filter_var, width=20).pack(side="left")

        self.chk_autoscroll = tk.BooleanVar(value=True)
        ttk.Checkbutton(log_bar, text="Auto-scroll", variable=self.chk_autoscroll).pack(side="right", padx=5)

        # Log Text Box
        log_box = ttk.Frame(self.tab_logs)
        log_box.pack(fill="both", expand=True)

        self.log_text = tk.Text(
            log_box,
            wrap="word",
            bg="#1e1e1e",
            fg="#d4d4d4",
            insertbackground="#ffffff",
            font=("Consolas", 10),
            relief="solid",
            borderwidth=1
        )
        log_scroll = ttk.Scrollbar(log_box, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=log_scroll.set)

        self.log_text.pack(side="left", fill="both", expand=True)
        log_scroll.pack(side="right", fill="y")

        # Color Tags for Log Levels
        self.log_text.tag_config("INFO", foreground="#d4d4d4")
        self.log_text.tag_config("SUCCESS", foreground="#4ec9b0", font=("Consolas", 10, "bold"))
        self.log_text.tag_config("WARNING", foreground="#ce9178", font=("Consolas", 10, "bold"))
        self.log_text.tag_config("ERROR", foreground="#f44747", font=("Consolas", 10, "bold"))
        self.log_text.tag_config("DEBUG", foreground="#808080")

    # =========================================================================
    # STATUS BAR
    # =========================================================================
    def _build_status_bar(self):
        self.status_bar = ttk.Frame(self.root, relief="sunken", padding="6 4")
        self.status_bar.pack(fill="x", side="bottom")

        self.lbl_status = ttk.Label(self.status_bar, text="Ready", font=("Segoe UI", 9))
        self.lbl_status.pack(side="left")

        self.lbl_status_profile = ttk.Label(self.status_bar, text="", font=("Segoe UI", 9, "bold"), foreground="#1e5bb8")
        self.lbl_status_profile.pack(side="right", padx=10)

        self.busy_prog = ttk.Progressbar(self.status_bar, mode="indeterminate", length=120)

    def set_busy(self, busy: bool, message: str = ""):
        self.is_busy = busy
        if busy:
            self.lbl_status.config(text=message or "Working...")
            self.busy_prog.pack(side="right", padx=5)
            self.busy_prog.start(10)
        else:
            self.lbl_status.config(text=message or "Ready")
            self.busy_prog.stop()
            self.busy_prog.pack_forget()

    # =========================================================================
    # LOGGING & QUEUE PROCESSING
    # =========================================================================
    def _on_log_received(self, formatted_entry: str, level: str):
        self.task_queue.put(("LOG", formatted_entry, level))

    def _run_on_ui(self, fn, *args):
        """Schedule fn(*args) on the Tk main thread. Worker threads must not touch widgets directly."""
        self.task_queue.put(("UI_CALL", fn, args))

    def _process_task_queue(self):
        """Process log messages and asynchronous task results on the Tkinter main thread."""
        try:
            while True:
                item = self.task_queue.get_nowait()
                msg_type = item[0]

                if msg_type == "LOG":
                    _, formatted_entry, level = item
                    self.log_text.insert("end", formatted_entry + "\n", level)
                    if self.chk_autoscroll.get():
                        self.log_text.see("end")

                elif msg_type == "REFRESH_STATUS_RESULT":
                    _, docker_ok, docker_ver, ctr_status, ora_ok, ora_info, mount_status = item
                    self._update_dashboard_ui(docker_ok, docker_ver, ctr_status, ora_ok, ora_info, mount_status)
                    self.set_busy(False, "Status refresh complete.")

                elif msg_type == "BACKUP_PROGRESS":
                    _, text, percent = item
                    self.lbl_backup_status.config(text=text)
                    self.backup_prog_bar["value"] = percent

                elif msg_type == "BACKUP_COMPLETE":
                    _, success, msg = item
                    self.set_busy(False, "Backup finished." if success else "Backup failed.")
                    self.btn_start_backup.config(state="normal")
                    self._refresh_dmp_files()
                    self._update_overview_text()
                    if success:
                        messagebox.showinfo("Backup Success", msg, parent=self.root)
                    else:
                        messagebox.showerror("Backup Failed", msg, parent=self.root)

                elif msg_type == "RESTORE_PROGRESS":
                    _, text, percent = item
                    self.lbl_restore_status.config(text=text)
                    self.restore_prog_bar["value"] = percent

                elif msg_type == "RESTORE_COMPLETE":
                    _, success, msg = item
                    self.set_busy(False, "Restore finished." if success else "Restore failed.")
                    self.btn_restore.config(state="normal")
                    self._update_overview_text()
                    if success:
                        messagebox.showinfo("Restore Success", msg, parent=self.root)
                    else:
                        messagebox.showerror("Restore Failed", msg, parent=self.root)

                elif msg_type == "VALIDATE_PROGRESS":
                    _, text, percent = item
                    self.lbl_restore_status.config(text=text)
                    self.restore_prog_bar["value"] = percent

                elif msg_type == "VALIDATE_COMPLETE":
                    _, success, details, msg = item
                    self.set_busy(False, "Validation complete." if success else "Validation failed.")
                    if success:
                        messagebox.showinfo("DMP Validation Passed", msg, parent=self.root)
                    else:
                        messagebox.showerror("DMP Validation Failed", msg, parent=self.root)

                elif msg_type == "SEND_DOCKER_PROGRESS":
                    _, text, percent = item
                    self.lbl_restore_status.config(text=text)
                    self.restore_prog_bar["value"] = percent

                elif msg_type == "SEND_DOCKER_COMPLETE":
                    _, success, msg, manual_cmd = item
                    self.set_busy(False, "Send to Docker complete." if success else "Send to Docker failed.")
                    if success:
                        self._show_send_docker_success_dialog(msg, manual_cmd)
                    else:
                        messagebox.showerror("Send to Docker Failed", msg, parent=self.root)

                elif msg_type == "UI_CALL":
                    _, fn, args = item
                    try:
                        fn(*args)
                    except Exception as e:
                        logger.error(f"UI callback failed: {e}")

                elif msg_type == "TASK_ERROR":
                    _, err_title, err_msg = item
                    self.set_busy(False, "Error occurred.")
                    messagebox.showerror(err_title, err_msg, parent=self.root)

                self.task_queue.task_done()
        except queue.Empty:
            pass

        self.root.after(100, self._process_task_queue)

    def _clear_logs(self):
        self.log_text.delete("1.0", "end")
        logger.clear()

    def _save_log_file(self):
        target = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save Log File",
            defaultextension=".log",
            filetypes=[("Log Files", "*.log"), ("Text Files", "*.txt"), ("All Files", "*.*")]
        )
        if target:
            if logger.save_to_custom_file(Path(target)):
                messagebox.showinfo("Log Saved", f"Log successfully saved to:\n{target}", parent=self.root)

    def _open_log_folder(self):
        log_dir = logger.get_log_dir()
        log_dir.mkdir(parents=True, exist_ok=True)
        system.current.open_path(str(log_dir))

    def _filter_logs(self):
        query = self.log_filter_var.get().strip().lower()
        self.log_text.delete("1.0", "end")
        history = logger.get_history()
        for t, lvl, msg in history:
            full_line = f"[{t}] [{lvl}] {msg}"
            if not query or query in full_line.lower():
                self.log_text.insert("end", full_line + "\n", lvl)
        if self.chk_autoscroll.get():
            self.log_text.see("end")

    # =========================================================================
    # PROFILE MANAGEMENT & DATA BINDING
    # =========================================================================
    def _load_active_profile_into_ui(self):
        all_profiles = self.profile_mgr.get_profile_names()
        active_name = self.profile_mgr.get_active_profile_name()
        active_data = self.profile_mgr.get_active_profile_data()

        # Update profile combo
        self.profile_combo["values"] = all_profiles
        self.profile_var.set(active_name)
        self.lbl_status_profile.config(text=f"Profile: {active_name}")

        # Populate form fields
        self._populate_form_fields(active_name, active_data)

        # Refresh Profiles Tree
        self._refresh_profiles_tree()

        # Refresh DMP list for this profile
        self._refresh_dmp_files()

        # Update Overview Text
        self._update_overview_text()

    def _populate_form_fields(self, name: str, data: dict):
        self.form_prof_name.set(name)
        self.form_container.set(data.get("container", ""))
        self.form_service.set(data.get("service", ""))
        self.form_username.set(data.get("username", ""))
        self.form_password.set(data.get("password", ""))
        self.form_port.set(str(data.get("port", 1521)))
        self.form_win_dump.set(data.get("windows_dump_path", ""))
        self.form_ctr_dump.set(data.get("container_dump_path", ""))
        self.form_docker_path.set(data.get("docker_path", "docker"))
        logger.set_active_password(data.get("password", ""))

    def _on_profile_selected(self, event=None):
        selected_name = self.profile_var.get()
        if selected_name and selected_name != self.profile_mgr.get_active_profile_name():
            self.profile_mgr.switch_profile(selected_name)

    def _on_profile_changed(self, name: str, data: dict):
        self._load_active_profile_into_ui()
        self._async_refresh_status()

    def _on_profile_tree_selected(self, event=None):
        selected = self.prof_tree.selection()
        if selected:
            prof_name = self.prof_tree.item(selected[0])["values"][0]
            data = self.profile_mgr.get_profile_data(prof_name)
            if data:
                self._populate_form_fields(prof_name, data)

    def _on_set_active_from_tree(self):
        selected = self.prof_tree.selection()
        if selected:
            prof_name = self.prof_tree.item(selected[0])["values"][0]
            self.profile_mgr.switch_profile(prof_name)

    def _refresh_profiles_tree(self):
        for item in self.prof_tree.get_children():
            self.prof_tree.delete(item)
        for name in self.profile_mgr.get_profile_names():
            data = self.profile_mgr.get_profile_data(name) or {}
            self.prof_tree.insert("", "end", values=(name, data.get("container", ""), data.get("service", "")))

    def _on_new_profile_dialog(self):
        dialog = tk.Toplevel(self.root)
        dialog.title("Create New Profile")
        dialog.geometry("380x160")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        ttk.Label(dialog, text="Enter unique profile name:", font=("Segoe UI", 10, "bold")).pack(pady=(15, 5))
        name_var = tk.StringVar(value="Oracle New Profile")
        entry = ttk.Entry(dialog, textvariable=name_var, width=35)
        entry.pack(pady=5)
        entry.focus_set()

        def _create():
            name = name_var.get().strip()
            if not name:
                messagebox.showwarning("Validation", "Profile name cannot be empty.", parent=dialog)
                return
            success, msg = self.profile_mgr.create_new_profile(name)
            if success:
                dialog.destroy()
            else:
                messagebox.showerror("Error", msg, parent=dialog)

        btn_box = ttk.Frame(dialog)
        btn_box.pack(pady=15)
        ttk.Button(btn_box, text="Create", style="Primary.TButton", command=_create).pack(side="left", padx=5)
        ttk.Button(btn_box, text="Cancel", command=dialog.destroy).pack(side="left", padx=5)

    def _on_clone_profile_dialog(self):
        active = self.profile_mgr.get_active_profile_name()
        dialog = tk.Toplevel(self.root)
        dialog.title(f"Clone Profile: {active}")
        dialog.geometry("380x160")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        ttk.Label(dialog, text=f"New profile name for clone of '{active}':", font=("Segoe UI", 9, "bold")).pack(pady=(15, 5))
        name_var = tk.StringVar(value=f"{active} (Copy)")
        entry = ttk.Entry(dialog, textvariable=name_var, width=35)
        entry.pack(pady=5)
        entry.focus_set()

        def _clone():
            name = name_var.get().strip()
            if not name:
                messagebox.showwarning("Validation", "Profile name cannot be empty.", parent=dialog)
                return
            success, msg = self.profile_mgr.clone_profile(active, name)
            if success:
                dialog.destroy()
            else:
                messagebox.showerror("Error", msg, parent=dialog)

        btn_box = ttk.Frame(dialog)
        btn_box.pack(pady=15)
        ttk.Button(btn_box, text="Clone", style="Primary.TButton", command=_clone).pack(side="left", padx=5)
        ttk.Button(btn_box, text="Cancel", command=dialog.destroy).pack(side="left", padx=5)

    def _on_delete_active_profile(self):
        active = self.profile_mgr.get_active_profile_name()
        if len(self.profile_mgr.get_profile_names()) <= 1:
            messagebox.showwarning("Warning", "Cannot delete the only remaining profile.", parent=self.root)
            return
        if messagebox.askyesno("Confirm Delete", f"Are you sure you want to delete profile '{active}'?", parent=self.root):
            success, msg = self.profile_mgr.delete_profile(active)
            if not success:
                messagebox.showerror("Error", msg, parent=self.root)

    def _on_quick_save_profile(self):
        self._save_profile_form()

    def _save_profile_form(self):
        prof_name = self.form_prof_name.get().strip()
        if not prof_name:
            messagebox.showwarning("Validation", "Profile name cannot be empty.", parent=self.root)
            return

        try:
            port_val = int(self.form_port.get().strip() or "1521")
        except ValueError:
            messagebox.showwarning("Validation", "Port must be a valid number.", parent=self.root)
            return

        active_data = self.profile_mgr.get_active_profile_data()
        data = {
            "container": self.form_container.get().strip(),
            "service": self.form_service.get().strip(),
            "username": self.form_username.get().strip(),
            "password": self.form_password.get().strip(),
            "port": port_val,
            "windows_dump_path": self.form_win_dump.get().strip(),
            "container_dump_path": self.form_ctr_dump.get().strip(),
            "docker_path": self.form_docker_path.get().strip() or "docker",
            "last_backup": active_data.get("last_backup", ""),
            "last_restore": active_data.get("last_restore", "")
        }

        success, msg = self.profile_mgr.save_profile(prof_name, data)
        if success:
            messagebox.showinfo("Saved", f"Profile '{prof_name}' saved successfully.", parent=self.root)
            self._load_active_profile_into_ui()
        else:
            messagebox.showerror("Error", msg, parent=self.root)

    def _browse_windows_dump_folder(self):
        current = self.form_win_dump.get().strip()
        initial = current if os.path.exists(current) else "C:\\"
        folder = filedialog.askdirectory(parent=self.root, title="Select Windows Dump Folder", initialdir=initial)
        if folder:
            self.form_win_dump.set(folder)

    def _open_windows_dump_folder(self):
        path_str = self.profile_mgr.get_active_profile_data().get("windows_dump_path", "")
        clean_path = sanitize_windows_path(path_str)
        if clean_path:
            p = Path(clean_path)
            p.mkdir(parents=True, exist_ok=True)
            system.current.open_path(str(p))
        else:
            messagebox.showwarning("Folder", "Windows dump folder path is empty.", parent=self.root)

    # =========================================================================
    # DMP FILE LISTING & DISCOVERY
    # =========================================================================
    def _refresh_dmp_files(self):
        profile = self.profile_mgr.get_active_profile_data()
        win_path = profile.get("windows_dump_path", "")
        dmp_list = self.restore_mgr.list_available_dump_files(win_path)
        # Files may have been replaced or the profile changed: forget detected schemas
        if hasattr(self, "dump_schema_cache"):
            self.dump_schema_cache.clear()

        # Update Backup Tab Tree
        for item in self.backup_tree.get_children():
            self.backup_tree.delete(item)
        for f in dmp_list:
            self.backup_tree.insert("", "end", values=(f["filename"], f["size_formatted"], f["modified_formatted"], f["path"]))

        # Update Restore Tab Tree
        self._populate_restore_dmp_tree(dmp_list)

    def _populate_restore_dmp_tree(self, dmp_list):
        for item in self.restore_dmp_tree.get_children():
            self.restore_dmp_tree.delete(item)

        filter_q = self.dmp_filter_var.get().strip().lower()
        for f in dmp_list:
            if not filter_q or filter_q in f["filename"].lower():
                self.restore_dmp_tree.insert("", "end", values=(f["filename"], f["size_formatted"], f["modified_formatted"], f["path"]))

    def _filter_dmp_list(self):
        profile = self.profile_mgr.get_active_profile_data()
        win_path = profile.get("windows_dump_path", "")
        dmp_list = self.restore_mgr.list_available_dump_files(win_path)
        self._populate_restore_dmp_tree(dmp_list)

    # =========================================================================
    # ASYNCHRONOUS ENGINE OPERATIONS
    # =========================================================================
    def _async_refresh_status(self):
        if self.is_busy:
            return
        self.set_busy(True, "Refreshing database status...")

        def _worker():
            profile = self.profile_mgr.get_active_profile_data()
            container = profile.get("container", "")
            
            # 1. Docker Engine
            dock_ok, dock_ver = self.docker_mgr.check_docker_engine()
            
            # 2. Container
            ctr_stat, ctr_msg = self.docker_mgr.check_container_status(container) if dock_ok else ("DOWN", "Docker down")
            
            # 3. Oracle DB
            ora_ok, ora_info, ora_msg = (False, {}, "")
            if dock_ok and ctr_stat == "running":
                ora_ok, ora_info, ora_msg = self.oracle_mgr.test_oracle_connection(profile)
            
            # 4. Mount
            mount_status = "UNKNOWN"
            if dock_ok and ctr_stat == "running":
                m_ok, resolved, _m_msg = self.docker_mgr.resolve_profile_paths(profile, strict=True)
                mount_status = "OK" if m_ok else "WARNING"
                if m_ok:
                    self._run_on_ui(self._save_resolved_paths, resolved)

            self.task_queue.put(("REFRESH_STATUS_RESULT", dock_ok, dock_ver, ctr_stat, ora_ok, ora_info, mount_status))

        threading.Thread(target=_worker, daemon=True).start()

    def _update_dashboard_ui(self, docker_ok, docker_ver, ctr_status, ora_ok, ora_info, mount_status):
        # 1. Docker
        if docker_ok:
            self.lbl_card_docker.config(text="RUNNING", foreground=self.success_color)
            self.lbl_card_docker_detail.config(text=docker_ver)
        else:
            self.lbl_card_docker.config(text="STOPPED", foreground=self.danger_color)
            self.lbl_card_docker_detail.config(text="Docker not responding")

        # 2. Container
        if ctr_status == "running":
            self.lbl_card_container.config(text="RUNNING", foreground=self.success_color)
            self.lbl_card_container_detail.config(text=f"Container: {self.profile_mgr.get_active_profile_data().get('container')}")
        else:
            self.lbl_card_container.config(text=ctr_status.upper(), foreground=self.danger_color if ctr_status != "paused" else self.warning_color)
            self.lbl_card_container_detail.config(text=f"Container: {self.profile_mgr.get_active_profile_data().get('container')}")

        # 3. Oracle
        if ora_ok:
            open_mode = ora_info.get("open_mode", "OPEN")
            self.lbl_card_oracle.config(text=open_mode, foreground=self.success_color)
            self.lbl_card_oracle_detail.config(text=f"DB: {ora_info.get('name', 'ORCL')} ({ora_info.get('service', '')})")
        else:
            self.lbl_card_oracle.config(text="UNAVAILABLE", foreground=self.danger_color)
            self.lbl_card_oracle_detail.config(text="Disconnected / Check credentials")

        # 4. History
        prof = self.profile_mgr.get_active_profile_data()
        self.lbl_card_last_backup.config(text=f"Backup: {prof.get('last_backup') or 'Never'}")
        self.lbl_card_last_restore.config(text=f"Restore: {prof.get('last_restore') or 'Never'}")

        self._update_overview_text(mount_status=mount_status)

    def _update_overview_text(self, mount_status: str = ""):
        prof = self.profile_mgr.get_active_profile_data()
        self.overview_text.config(state="normal")
        self.overview_text.delete("1.0", "end")

        content = f"""Active Profile:       {self.profile_mgr.get_active_profile_name()}
Docker Container:     {prof.get('container')}
Oracle Service/SID:   {prof.get('service')}
Oracle User / Port:   {prof.get('username')} / {prof.get('port')}
Windows DMP Folder:   {prof.get('windows_dump_path')}
Container DMP Folder: {prof.get('container_dump_path')}
Docker Mount Status:  {mount_status or 'Not checked'}
Last Export (Backup): {prof.get('last_backup') or 'Never'}
Last Import (Restore):{prof.get('last_restore') or 'Never'}
"""
        self.overview_text.insert("end", content)
        self.overview_text.config(state="disabled")

    def _async_test_docker(self):
        if self.is_busy:
            return
        self.set_busy(True, "Testing Docker connection...")

        def _worker():
            ok, msg = self.docker_mgr.check_docker_engine()
            prof = self.profile_mgr.get_active_profile_data()
            ctr = prof.get("container", "")
            stat, stat_msg = self.docker_mgr.check_container_status(ctr)
            full_msg = f"{msg}\n{stat_msg}"

            def _done():
                self.set_busy(False, "Docker test complete.")
                if ok and stat == "running":
                    messagebox.showinfo("Docker Test: OK", full_msg, parent=self.root)
                else:
                    messagebox.showwarning("Docker Test: Issues Found", full_msg, parent=self.root)
            self._run_on_ui(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _async_test_oracle(self):
        if self.is_busy:
            return
        self.set_busy(True, "Testing Oracle SQL*Plus connection...")

        def _worker():
            prof = self.profile_mgr.get_active_profile_data()
            ok, info, msg = self.oracle_mgr.test_oracle_connection(prof)

            def _done():
                self.set_busy(False, "Oracle test complete.")
                if ok:
                    messagebox.showinfo("Oracle Test: Success", msg, parent=self.root)
                else:
                    messagebox.showerror("Oracle Test: Failed", msg, parent=self.root)
            self._run_on_ui(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _async_check_mount(self):
        if self.is_busy:
            return
        self.set_busy(True, "Checking Docker bind mounts...")

        def _worker():
            prof = self.profile_mgr.get_active_profile_data()
            container = prof.get("container", "")
            ok, resolved, msg = self.docker_mgr.resolve_profile_paths(prof)
            _s, _m, mounts = self.docker_mgr.validate_mount_path(container, "", "")
            mount_details = "\n".join(f"• [{m['type']}] {m['source']} -> {m['destination']} ({m['mode']})" for m in mounts)
            if ok:
                full_res = (
                    f"Windows folder:   {resolved.get('windows_dump_path')}\n"
                    f"Container folder: {resolved.get('container_dump_path')}\n\n"
                    f"{msg}\n\nContainer Mounts:\n{mount_details or 'None found'}"
                )
            else:
                full_res = f"{msg}\n\nContainer Mounts:\n{mount_details or 'None found'}"

            def _done():
                self.set_busy(False, "Mount inspection complete.")
                if ok:
                    self._save_resolved_paths(resolved)
                    messagebox.showinfo("Mount Check: OK", full_res, parent=self.root)
                else:
                    messagebox.showwarning("Mount Check: Problem", full_res, parent=self.root)
            self._run_on_ui(_done)

        threading.Thread(target=_worker, daemon=True).start()

    def _save_resolved_paths(self, resolved: dict):
        """Store auto-detected dump folders in the active profile when they changed."""
        name = self.profile_mgr.get_active_profile_name()
        current = self.profile_mgr.get_active_profile_data()
        win_new = resolved.get("windows_dump_path", "")
        ctr_new = resolved.get("container_dump_path", "")
        if not win_new or not ctr_new:
            return
        if current.get("windows_dump_path") == win_new and current.get("container_dump_path") == ctr_new:
            return
        data = dict(current)
        data["windows_dump_path"] = win_new
        data["container_dump_path"] = ctr_new
        ok, _msg = self.profile_mgr.save_profile(name, data)
        if ok:
            logger.info(f"Profile '{name}' dump folders updated from container mapping: {win_new} -> {ctr_new}")

    def _autodetect_dump_paths(self):
        """Fill the profile form's dump folders from the container's folder mapping."""
        container = self.form_container.get().strip()
        if not container:
            messagebox.showwarning("Auto-detect", "Enter the container name first.", parent=self.root)
            return
        if self.is_busy:
            return
        win_hint = self.form_win_dump.get().strip()
        self.set_busy(True, f"Detecting folders mapped into '{container}'...")

        def _worker():
            ok, info, msg = self.docker_mgr.resolve_dump_mount(container, win_hint)
            if not ok and win_hint:
                # The typed folder isn't mapped: try to find the mapping on its own
                ok, info, msg2 = self.docker_mgr.resolve_dump_mount(container, "")
                if ok:
                    msg = f"'{win_hint}' is not mapped into the container, so the mapped folder was used instead.\n{msg2}"

            def _done():
                self.set_busy(False, "Auto-detect finished.")
                if ok:
                    self.form_win_dump.set(info["windows_path"])
                    self.form_ctr_dump.set(info["container_path"])
                    messagebox.showinfo("Auto-detect", f"{msg}\n\nClick 'Save Profile Changes' to keep it.", parent=self.root)
                else:
                    messagebox.showwarning("Auto-detect", msg, parent=self.root)
            self._run_on_ui(_done)

        threading.Thread(target=_worker, daemon=True).start()

    # =========================================================================
    # BACKUP EXECUTION
    # =========================================================================
    def _async_start_backup(self):
        if self.is_busy:
            return
        
        prof = self.profile_mgr.get_active_profile_data()
        mode = self.backup_mode_var.get()
        target = self.backup_target_var.get()
        prefix = self.backup_prefix_var.get().strip() or "ORACLE_BACKUP"

        if mode in ["SCHEMA", "TABLES"] and not target.strip():
            messagebox.showwarning("Validation", f"Please specify target name(s) for {mode} backup mode.", parent=self.root)
            return

        is_comp = self.chk_backup_compress.get()
        raw_comp_choice = self.backup_compress_type_var.get()
        if "GZIP" in raw_comp_choice:
            comp_fmt = "GZIP"
        elif "COMPRESSION=ALL" in raw_comp_choice:
            comp_fmt = "ORACLE_NATIVE"
        elif "METADATA_ONLY" in raw_comp_choice:
            comp_fmt = "METADATA_ONLY"
        elif "ZIP" in raw_comp_choice:
            comp_fmt = "ZIP"
        else:
            comp_fmt = "GZIP"

        if not messagebox.askyesno(
            "Confirm Database Backup",
            f"Start Oracle Data Pump Export for profile '{self.profile_mgr.get_active_profile_name()}'?\n\n"
            f"• Mode: {mode}\n"
            f"• Compression: {'Enabled (' + comp_fmt + ')' if is_comp else 'Disabled'}\n"
            f"• Destination: {prof.get('windows_dump_path')}",
            parent=self.root
        ):
            return

        self.set_busy(True, "Executing Data Pump backup...")
        self.btn_start_backup.config(state="disabled")

        def _progress(text, pct):
            self.task_queue.put(("BACKUP_PROGRESS", text, pct))

        def _worker():
            success, msg, dmp_path = self.backup_mgr.execute_backup(
                profile=prof,
                progress_callback=_progress,
                backup_type=mode,
                custom_target=target,
                custom_prefix=prefix,
                compress=is_comp,
                compress_format=comp_fmt
            )
            self.task_queue.put(("BACKUP_COMPLETE", success, msg))

        threading.Thread(target=_worker, daemon=True).start()

    # =========================================================================
    # RESTORE EXECUTION & CONFIRMATION
    # =========================================================================
    def _validate_selected_dmp(self):
        selected = self.restore_dmp_tree.selection()
        if not selected:
            messagebox.showwarning("Selection", "Please select a DMP file from the list first.", parent=self.root)
            return
        item = self.restore_dmp_tree.item(selected[0])
        dmp_name = item["values"][0]

        if self.is_busy:
            return

        prof = self.profile_mgr.get_active_profile_data()
        self.set_busy(True, f"Validating {dmp_name} with Oracle Data Pump...")

        def _progress(text, pct):
            self.task_queue.put(("VALIDATE_PROGRESS", text, pct))

        def _worker():
            success, details, msg = self.restore_mgr.validate_dump_file(
                profile=prof,
                dmp_filename=dmp_name,
                progress_callback=_progress
            )
            self.task_queue.put(("VALIDATE_COMPLETE", success, details, msg))

        threading.Thread(target=_worker, daemon=True).start()

    def _confirm_and_restore(self):
        selected = self.restore_dmp_tree.selection()
        if not selected:
            messagebox.showwarning("Selection", "Please select a DMP file from the list to restore.", parent=self.root)
            return

        item = self.restore_dmp_tree.item(selected[0])
        dmp_name = item["values"][0]
        size_str = item["values"][1]

        # Validate & format REMAP_SCHEMA
        old_schema = self.remap_schema_old_var.get().strip()
        new_schema = self.remap_schema_new_var.get().strip()
        sanitized_remap_schema = ""
        if old_schema or new_schema:
            try:
                sanitized_remap_schema = self.restore_mgr.sanitize_remap_schema(old_schema, new_schema)
                if ":" in sanitized_remap_schema:
                    p = sanitized_remap_schema.split(":")
                    self.remap_schema_old_var.set(p[0])
                    self.remap_schema_new_var.set(p[1])
            except ValueError as ve:
                messagebox.showerror(
                    "Invalid Remap Schema",
                    f"{ve}\n\nPlease enter both the Old Schema and New Schema name.",
                    parent=self.root
                )
                return

        # Validate & format REMAP_TABLESPACE
        old_tbs = self.remap_tbs_old_var.get().strip()
        new_tbs = self.remap_tbs_new_var.get().strip()
        sanitized_remap_tbs = ""
        if old_tbs or new_tbs:
            try:
                sanitized_remap_tbs = self.restore_mgr.sanitize_remap_tablespace(old_tbs, new_tbs)
                if ":" in sanitized_remap_tbs:
                    p = sanitized_remap_tbs.split(":")
                    self.remap_tbs_old_var.set(p[0])
                    self.remap_tbs_new_var.set(p[1])
            except ValueError as ve:
                messagebox.showerror(
                    "Invalid Remap Tablespace",
                    f"{ve}\n\nPlease enter both the Old Tablespace and New Tablespace name.",
                    parent=self.root
                )
                return

        prof = self.profile_mgr.get_active_profile_data()
        mode = self.restore_mode_var.get()
        target = self.restore_target_var.get().strip()

        # Read the schema list from the dump first (once per file), then come back here.
        if self._is_plain_dmp(dmp_name) and dmp_name not in self.dump_schema_cache:
            if self.is_busy:
                return
            self._start_schema_detection(dmp_name, self._confirm_and_restore)
            return

        dump_schemas = self.dump_schema_cache.get(dmp_name)
        if dump_schemas:
            requested = [s.strip().upper() for s in target.split(",") if s.strip()] if mode == "SCHEMA" else []
            remap_srcs = [p.split(":")[0].strip() for p in sanitized_remap_schema.split(",") if ":" in p]
            missing = [s for s in requested + remap_srcs if s not in dump_schemas]
            if missing:
                found = ", ".join(dump_schemas)
                if len(dump_schemas) == 1 and messagebox.askyesno(
                    "Schema Not in Dump",
                    f"Schema {', '.join(missing)} is not in '{dmp_name}'.\n"
                    f"The dump contains: {found}\n\n"
                    f"Use {dump_schemas[0]} as the source schema instead?\n"
                    f"(It will be restored as "
                    f"{self.remap_schema_new_var.get().strip().upper() or dump_schemas[0]}.)",
                    parent=self.root,
                ):
                    self.remap_schema_old_var.set(dump_schemas[0])
                    if mode == "SCHEMA":
                        self.restore_target_var.set(dump_schemas[0])
                    self._confirm_and_restore()
                elif len(dump_schemas) != 1:
                    messagebox.showerror(
                        "Schema Not in Dump",
                        f"Schema {', '.join(missing)} is not in '{dmp_name}'.\n"
                        f"The dump contains: {found}\n\nPlease correct the schema names.",
                        parent=self.root,
                    )
                return

        affected = self._affected_schemas(mode, target, sanitized_remap_schema, dmp_name)

        # Create Dedicated Restore & Drop Modal Dialog
        modal = tk.Toplevel(self.root)
        modal.title("Database Restore & Drop Confirmation")
        modal_w, modal_h = 620, 560

        # Center modal over main window
        root_x = self.root.winfo_rootx()
        root_y = self.root.winfo_rooty()
        root_w = self.root.winfo_width()
        root_h = self.root.winfo_height()
        pos_x = max(50, root_x + (root_w - modal_w) // 2)
        pos_y = max(50, root_y + (root_h - modal_h) // 2)
        modal.geometry(f"{modal_w}x{modal_h}+{pos_x}+{pos_y}")
        modal.minsize(580, 480)
        modal.transient(self.root)
        modal.grab_set()

        # 1. ALWAYS PACK BOTTOM BUTTON BAR FIRST (ensures it is NEVER cut off)
        btn_box = ttk.Frame(modal, padding="15 12")
        btn_box.pack(side="bottom", fill="x")

        ttk.Separator(modal, orient="horizontal").pack(side="bottom", fill="x")

        # Top Header
        top_box = ttk.Frame(modal, padding="15 12 15 5")
        top_box.pack(fill="x")
        ttk.Label(top_box, text="⚡ Oracle Database Restore Configuration", font=("Segoe UI", 12, "bold"), foreground=self.primary_color).pack(anchor="w")

        info_card = ttk.Frame(modal, style="Card.TFrame", padding="10")
        info_card.pack(fill="x", padx=15, pady=6)

        ttk.Label(info_card, text=f"• DMP Backup:   {dmp_name} ({size_str})", font=("Segoe UI", 9, "bold"), background=self.card_bg).pack(anchor="w")
        ttk.Label(info_card, text=f"• Container:    {prof.get('container')} | Service: {prof.get('service')}", font=("Segoe UI", 9), background=self.card_bg).pack(anchor="w")
        ttk.Label(info_card, text=f"• Target Mode:  {mode}", font=("Segoe UI", 9), background=self.card_bg).pack(anchor="w")
        if sanitized_remap_schema:
            ttk.Label(info_card, text=f"• Remap Schema: {sanitized_remap_schema}", font=("Segoe UI", 9, "bold"), foreground=self.primary_color, background=self.card_bg).pack(anchor="w")
        if sanitized_remap_tbs:
            ttk.Label(info_card, text=f"• Remap TBS:    {sanitized_remap_tbs}", font=("Segoe UI", 9), background=self.card_bg).pack(anchor="w")
        if dump_schemas:
            ttk.Label(info_card, text=f"• In dump:      {', '.join(dump_schemas)}", font=("Segoe UI", 9), background=self.card_bg).pack(anchor="w")

        # Options Frame
        opts_frame = ttk.LabelFrame(modal, text=" Restore & Schema Options ", padding="10")
        opts_frame.pack(fill="both", expand=True, padx=15, pady=6)

        # Schemas the restore will write to (after remapping)
        r_schema = ttk.Frame(opts_frame)
        r_schema.pack(fill="x", pady=4)
        ttk.Label(r_schema, text="Affected Schema(s):", width=18, font=("Segoe UI", 9, "bold")).pack(side="left")
        modal_schema_var = tk.StringVar(value=", ".join(affected))
        ttk.Entry(r_schema, textvariable=modal_schema_var, width=36, state="readonly").pack(side="left", padx=5)
        if not affected:
            ttk.Label(opts_frame, text="(Determined from the dump when the restore starts)", style="SubHeader.TLabel").pack(anchor="w")

        # Strategy Choice
        ttk.Label(opts_frame, text="Select Restore Strategy:", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(8, 4))
        strategy_var = tk.StringVar(value="DROP_AND_RESTORE")
        strategies = [
            ("🗑 Drop affected schema(s) CASCADE, then restore fresh (clean import)", "DROP_AND_RESTORE"),
            ("🔄 Keep schema, replace existing tables (TABLE_EXISTS_ACTION=REPLACE)", "REPLACE"),
            ("🧹 Keep tables, delete their rows and reload (TABLE_EXISTS_ACTION=TRUNCATE)", "TRUNCATE"),
            ("➕ Append rows to existing tables (TABLE_EXISTS_ACTION=APPEND)", "APPEND"),
            ("⏭ Only create missing objects, skip existing tables (TABLE_EXISTS_ACTION=SKIP)", "SKIP"),
        ]
        for label, value in strategies:
            ttk.Radiobutton(opts_frame, text=label, variable=strategy_var, value=value).pack(anchor="w", pady=2)

        # Modal Execution Callback
        def _execute_modal_choice():
            choice = strategy_var.get()
            schema_name = modal_schema_var.get().strip().upper()

            if choice == "DROP_AND_RESTORE":
                to_drop = schema_name or "the schema(s) found in the dump"
                if not messagebox.askyesno(
                    "Confirm Drop & Restore",
                    f"This will DROP {to_drop} CASCADE (all objects and data) and then import "
                    f"'{dmp_name}'.\n\nContinue?",
                    icon="warning",
                    parent=modal,
                ):
                    return

            # Prepare restore options
            drop_before = (choice == "DROP_AND_RESTORE")
            exists_action = choice if choice in ("REPLACE", "TRUNCATE", "APPEND", "SKIP") else "DEFAULT"

            # In SCHEMA mode with REMAP_SCHEMA, determine source schema from input or remap string
            schemas_for_impdp = ""
            if mode == "SCHEMA":
                if self.restore_target_var.get().strip():
                    schemas_for_impdp = self.restore_target_var.get().strip()
                elif sanitized_remap_schema and ":" in sanitized_remap_schema:
                    schemas_for_impdp = sanitized_remap_schema.split(":")[0].strip()
                else:
                    schemas_for_impdp = schema_name

            restore_opts = {
                "mode": mode,
                "schemas": schemas_for_impdp,
                "tables": target if mode == "TABLES" else "",
                "remap_schema": sanitized_remap_schema,
                "remap_tablespace": sanitized_remap_tbs,
                "table_exists_action": exists_action,
                "disable_constraints": self.chk_disable_const.get(),
                "skip_statistics": self.chk_skip_stats.get(),
                "drop_schema_before_restore": drop_before,
                "dump_schemas": dump_schemas or None
            }

            modal.destroy()
            self.set_busy(True, f"Restoring {dmp_name}...")
            self.btn_restore.config(state="disabled")

            def _progress(text, pct):
                self.task_queue.put(("RESTORE_PROGRESS", text, pct))

            def _worker():
                success, msg = self.restore_mgr.execute_restore(
                    profile=prof,
                    dmp_filename=dmp_name,
                    restore_options=restore_opts,
                    progress_callback=_progress
                )
                self.task_queue.put(("RESTORE_COMPLETE", success, msg))

            threading.Thread(target=_worker, daemon=True).start()

        # Attach buttons to the bottom button bar
        btn_submit = ttk.Button(btn_box, text="⚡ START RESTORE", style="Accent.TButton", command=_execute_modal_choice)
        btn_submit.pack(side="left", padx=5)

        btn_cancel = ttk.Button(btn_box, text="Cancel", command=modal.destroy)
        btn_cancel.pack(side="right", padx=5)

    def _on_drop_schema_dialog(self):
        # Only pre-fill a name the user typed; never guess what to drop.
        target = self.remap_schema_new_var.get().strip() or self.restore_target_var.get().strip()

        dialog = tk.Toplevel(self.root)
        dialog.title("Drop Oracle Schema (CASCADE)")
        diag_w, diag_h = 460, 220
        root_x = self.root.winfo_rootx()
        root_y = self.root.winfo_rooty()
        root_w = self.root.winfo_width()
        root_h = self.root.winfo_height()
        pos_x = max(50, root_x + (root_w - diag_w) // 2)
        pos_y = max(50, root_y + (root_h - diag_h) // 2)
        dialog.geometry(f"{diag_w}x{diag_h}+{pos_x}+{pos_y}")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        # Bottom buttons first
        btn_box = ttk.Frame(dialog, padding="15 10")
        btn_box.pack(side="bottom", fill="x")
        ttk.Separator(dialog, orient="horizontal").pack(side="bottom", fill="x")

        ttk.Label(dialog, text="⚠️ CAUTION: DROP SCHEMA CASCADE", font=("Segoe UI", 11, "bold"), foreground=self.danger_color).pack(pady=(15, 4))
        ttk.Label(dialog, text="This will permanently delete the user and all tables/objects!", font=("Segoe UI", 9)).pack(pady=(0, 10))

        r = ttk.Frame(dialog)
        r.pack(pady=4)
        ttk.Label(r, text="Schema Name:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=5)
        schema_var = tk.StringVar(value=target.upper())
        ttk.Entry(r, textvariable=schema_var, width=25).pack(side="left", padx=5)

        def _do_drop():
            user_to_drop = schema_var.get().strip().upper()
            if not user_to_drop:
                messagebox.showwarning("Validation", "Schema name cannot be empty.", parent=dialog)
                return

            if not messagebox.askyesno(
                "FINAL CONFIRMATION",
                f"Are you ABSOLUTELY SURE you want to drop schema '{user_to_drop}' CASCADE?",
                icon="warning",
                parent=dialog
            ):
                return

            dialog.destroy()
            self.set_busy(True, f"Dropping schema '{user_to_drop}' CASCADE...")

            def _worker():
                prof = self.profile_mgr.get_active_profile_data()
                ok, msg = self.oracle_mgr.drop_schema_cascade(prof, user_to_drop)
                def _done():
                    self.set_busy(False, "Drop schema finished.")
                    if ok:
                        messagebox.showinfo("Drop Schema Success", msg, parent=self.root)
                    else:
                        messagebox.showerror("Drop Schema Failed", msg, parent=self.root)
                self._run_on_ui(_done)

            threading.Thread(target=_worker, daemon=True).start()

        ttk.Button(btn_box, text="🗑 DROP SCHEMA CASCADE", style="Danger.TButton", command=_do_drop).pack(side="left", padx=5)
        ttk.Button(btn_box, text="Cancel", command=dialog.destroy).pack(side="right", padx=5)

    def _on_send_file_to_docker(self):
        """Send selected or browsed DMP file from Windows to Docker container for manual restore."""
        if self.is_busy:
            return

        prof = self.profile_mgr.get_active_profile_data()
        container = prof.get("container", "").strip()
        ctr_dump = (prof.get("container_dump_path") or "/opt/oracle/oradata/dpdump").strip()

        # Check if a file is selected in treeview
        selected_file_path = ""
        selected = self.restore_dmp_tree.selection()
        if selected:
            item = self.restore_dmp_tree.item(selected[0])
            selected_file_path = item["values"][3]  # Full Windows path

        # Open Send to Docker dialog
        dialog = tk.Toplevel(self.root)
        dialog.title("Send File from Windows to Docker Container")
        diag_w, diag_h = 600, 280
        root_x = self.root.winfo_rootx()
        root_y = self.root.winfo_rooty()
        root_w = self.root.winfo_width()
        root_h = self.root.winfo_height()
        pos_x = max(50, root_x + (root_w - diag_w) // 2)
        pos_y = max(50, root_y + (root_h - diag_h) // 2)
        dialog.geometry(f"{diag_w}x{diag_h}+{pos_x}+{pos_y}")
        dialog.resizable(False, False)
        dialog.transient(self.root)
        dialog.grab_set()

        # Bottom buttons first
        btn_box = ttk.Frame(dialog, padding="15 10")
        btn_box.pack(side="bottom", fill="x")
        ttk.Separator(dialog, orient="horizontal").pack(side="bottom", fill="x")

        ttk.Label(dialog, text="📤 Copy File to Docker Container (Manual Restore)", font=("Segoe UI", 11, "bold"), foreground=self.primary_color).pack(anchor="w", padx=15, pady=(12, 4))
        ttk.Label(dialog, text="Transfer a dump file directly into the container so you can run impdp manually.", font=("Segoe UI", 9)).pack(anchor="w", padx=15, pady=(0, 8))

        form = ttk.Frame(dialog, padding="15 5")
        form.pack(fill="x")

        # Windows Source File
        r1 = ttk.Frame(form)
        r1.pack(fill="x", pady=4)
        ttk.Label(r1, text="Windows File:", width=16, font=("Segoe UI", 9, "bold")).pack(side="left")
        file_path_var = tk.StringVar(value=selected_file_path)
        ttk.Entry(r1, textvariable=file_path_var, width=44).pack(side="left", padx=5)

        def _browse_file():
            chosen = filedialog.askopenfilename(
                parent=dialog,
                title="Select Dump / Backup File",
                filetypes=[
                    ("Oracle Dump / Archives", "*.dmp;*.dmp.gz;*.gz;*.zip"),
                    ("All Files", "*.*")
                ]
            )
            if chosen:
                file_path_var.set(chosen)

        ttk.Button(r1, text="Browse...", command=_browse_file).pack(side="left")

        # Container Destination
        r2 = ttk.Frame(form)
        r2.pack(fill="x", pady=4)
        ttk.Label(r2, text="Container Path:", width=16, font=("Segoe UI", 9, "bold")).pack(side="left")
        ctr_dest_var = tk.StringVar(value=ctr_dump)
        ttk.Entry(r2, textvariable=ctr_dest_var, width=44).pack(side="left", padx=5)

        def _do_send():
            src_file = file_path_var.get().strip()
            dest_path = ctr_dest_var.get().strip()

            if not src_file or not os.path.exists(src_file):
                messagebox.showwarning("Validation", "Please select a valid Windows file.", parent=dialog)
                return
            if not dest_path:
                messagebox.showwarning("Validation", "Container target path cannot be empty.", parent=dialog)
                return

            dialog.destroy()
            self.set_busy(True, f"Copying {Path(src_file).name} to Docker container '{container}'...")

            def _progress(text, pct):
                self.task_queue.put(("SEND_DOCKER_PROGRESS", text, pct))

            def _worker():
                ok, msg, manual_cmd = self.restore_mgr.send_file_to_docker(
                    profile=prof,
                    windows_file_path=src_file,
                    target_container_path=dest_path,
                    progress_callback=_progress
                )
                self.task_queue.put(("SEND_DOCKER_COMPLETE", ok, msg, manual_cmd))

            threading.Thread(target=_worker, daemon=True).start()

        ttk.Button(btn_box, text="📤 Send to Container", style="Accent.TButton", command=_do_send).pack(side="left", padx=5)
        ttk.Button(btn_box, text="Cancel", command=dialog.destroy).pack(side="right", padx=5)

    def _show_send_docker_success_dialog(self, msg: str, manual_cmd: str):
        """Show success modal with copyable manual impdp command."""
        dialog = tk.Toplevel(self.root)
        dialog.title("File Sent to Docker - Manual Restore Command")
        diag_w, diag_h = 660, 340
        root_x = self.root.winfo_rootx()
        root_y = self.root.winfo_rooty()
        root_w = self.root.winfo_width()
        root_h = self.root.winfo_height()
        pos_x = max(50, root_x + (root_w - diag_w) // 2)
        pos_y = max(50, root_y + (root_h - diag_h) // 2)
        dialog.geometry(f"{diag_w}x{diag_h}+{pos_x}+{pos_y}")
        dialog.resizable(True, True)
        dialog.transient(self.root)
        dialog.grab_set()

        # Bottom buttons
        btn_box = ttk.Frame(dialog, padding="15 10")
        btn_box.pack(side="bottom", fill="x")
        ttk.Separator(dialog, orient="horizontal").pack(side="bottom", fill="x")

        ttk.Label(dialog, text="✅ File Copied to Container Successfully", font=("Segoe UI", 11, "bold"), foreground=self.success_color).pack(anchor="w", padx=15, pady=(12, 4))

        info_frame = ttk.Frame(dialog, padding="15 5")
        info_frame.pack(fill="both", expand=True)

        ttk.Label(info_frame, text=msg, font=("Segoe UI", 9), justify="left").pack(anchor="w", pady=(0, 8))

        ttk.Label(info_frame, text="Manual impdp Command Line:", font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(4, 2))
        cmd_text = tk.Text(info_frame, height=3, font=("Consolas", 9), wrap="word", bg="#1e1e1e" if self.is_dark else "#f5f5f5", fg="#d4d4d4" if self.is_dark else "#1e1e1e")
        cmd_text.insert("1.0", manual_cmd)
        cmd_text.pack(fill="x", pady=2)

        def _copy_cmd():
            self.root.clipboard_clear()
            self.root.clipboard_append(manual_cmd)
            self.root.update()
            messagebox.showinfo("Copied", "Manual impdp command copied to clipboard!", parent=dialog)

        ttk.Button(btn_box, text="📋 Copy Command", style="Primary.TButton", command=_copy_cmd).pack(side="left", padx=5)
        ttk.Button(btn_box, text="Close", command=dialog.destroy).pack(side="right", padx=5)


