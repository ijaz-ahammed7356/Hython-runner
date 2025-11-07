from pathlib import Path
import threading
import queue
import sys
import shutil
import os
import getpass
import re

from PyQt5 import QtWidgets, QtCore, QtGui

from .config import load_settings
from .scanner import scan_shots_root
from .hython_runner import run_template


class LogEmitter(QtCore.QObject):
    line = QtCore.pyqtSignal(str)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, settings_path: str = None):
        super().__init__()
        self.setWindowTitle('Houdini Template Auto')
        self.resize(900, 600)

        self.settings = load_settings(settings_path) if settings_path else load_settings()

        self._build_ui()
        self._load_shots()

        self.log_emitter = LogEmitter()
        self.log_emitter.line.connect(self._append_log)
        # also handle log lines for progress parsing
        self.log_emitter.line.connect(self._handle_log_line)

    def _build_ui(self):
        # Set window style including dark theme
        self.setStyleSheet('''
            QMainWindow {
                background: #1e1e1e;
            }
            QWidget {
                color: #e0e0e0;
            }
            QComboBox {
                background: #2d2d2d;
                border: 1px solid #3d3d3d;
                border-radius: 6px;
                padding: 5px;
                min-width: 6em;
            }
            QComboBox:hover {
                border-color: #4d4d4d;
                background: #323232;
            }
            QComboBox:focus {
                border-color: #5d5d5d;
            }
            QComboBox::drop-down {
                border: none;
                width: 20px;
            }
            QComboBox::down-arrow {
                image: url(none);
                border-left: 5px solid transparent;
                border-right: 5px solid transparent;
                border-top: 5px solid #808080;
                width: 0;
                height: 0;
                margin-right: 5px;
            }
            QProgressBar {
                border: none;
                border-radius: 6px;
                background: #2d2d2d;
                height: 12px;
                text-align: center;
            }
            QProgressBar::chunk {
                border-radius: 6px;
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff9a3c, stop:1 #ff6a00);
            }
            QLabel {
                color: #c0c0c0;
            }
            QGroupBox {
                border: 1px solid #3d3d3d;
                border-radius: 8px;
                margin-top: 1em;
                padding-top: 1em;
                color: #c0c0c0;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                subcontrol-position: top center;
                padding: 0 5px;
            }
            QTextEdit {
                background: #2d2d2d;
                border: 1px solid #3d3d3d;
                border-radius: 8px;
                padding: 5px;
                color: #e0e0e0;
            }
            QCheckBox {
                color: #c0c0c0;
            }
            QCheckBox::indicator {
                width: 18px;
                height: 18px;
                border-radius: 4px;
                border: 2px solid #3d3d3d;
            }
            QCheckBox::indicator:checked {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ff9a3c, stop:1 #ff6a00);
                border-color: transparent;
                image: url(none);
            }
        ''')
        
        central = QtWidgets.QWidget()
        self.setCentralWidget(central)
        layout = QtWidgets.QVBoxLayout(central)

        # Modern header with glass effect and gradient
        header = QtWidgets.QWidget()
        header.setMinimumHeight(80)
        header.setStyleSheet('''
            QWidget {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, 
                    stop:0 rgba(74, 158, 255, 0.1), 
                    stop:0.5 rgba(72, 136, 255, 0.15),
                    stop:1 rgba(74, 158, 255, 0.1));
                border-radius: 12px;
            }
        ''')
        header_layout = QtWidgets.QHBoxLayout(header)
        header_layout.setContentsMargins(20, 10, 20, 10)
        
        title_block = QtWidgets.QVBoxLayout()
        title = QtWidgets.QLabel()
        # use rich text so the first letter of each word can be orange
        title.setText('<span style="font-size:24pt; font-weight:600;">'
                      '<span style="color:#ff7f11">H</span>oudini '
                      '<span style="color:#ff7f11">T</span>emplate '
                      '<span style="color:#ff7f11">A</span>uto</span>')
        title.setStyleSheet('''
            font-size: 24pt;
            font-weight: 600;
            padding: 0;
            margin: 0;
        ''')
        subtitle = QtWidgets.QLabel('Houdini template runner & manager')
        subtitle.setStyleSheet('''
            font-size: 11pt;
            color: #8ca0bd;
            padding: 0;
            margin: 0;
            margin-top: -5px;
        ''')
        title_block.addWidget(title)
        title_block.addWidget(subtitle)
        header_layout.addLayout(title_block)
        
        header_layout.addStretch()
        
        # Animated accent bar
        accent = QtWidgets.QFrame()
        accent.setFixedSize(160, 4)
        accent.setStyleSheet('''
            QFrame {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, 
                        stop:0 #ff9a3c,
                    stop:0.5 #ff8a3c,
                    stop:1 #ff6a00);
                border-radius: 2px;
            }
        ''')
        
        # Add a glow effect
        glow = QtWidgets.QGraphicsDropShadowEffect()
        glow.setBlurRadius(15)
        glow.setColor(QtGui.QColor('#ff7f11'))
        glow.setOffset(0, 0)
        accent.setGraphicsEffect(glow)
        
        header_layout.addWidget(accent)
        layout.addWidget(header)

        # subtle card styling for main area
        central.setStyleSheet('QWidget { background: transparent; }')
        form = QtWidgets.QFormLayout()
        self.sequence_cb = QtWidgets.QComboBox()
        self.shot_cb = QtWidgets.QComboBox()
        self.character_cb = QtWidgets.QComboBox()
        self.character_cb.setEnabled(False)
        self.version_cb = QtWidgets.QComboBox()

        form.addRow('Sequence:', self.sequence_cb)
        form.addRow('Shot:', self.shot_cb)
        form.addRow('Character:', self.character_cb)
        form.addRow('Version:', self.version_cb)

        layout.addLayout(form)

        # Templates
        hbox = QtWidgets.QHBoxLayout()
        self.templates_list = QtWidgets.QListWidget()
        self.templates_list.setSelectionMode(QtWidgets.QAbstractItemView.SingleSelection)
        # Enhanced templates list with modern styling
        self.templates_list.setStyleSheet('''
            QListWidget {
                background: #2d2d2d;
                border-radius: 10px;
                padding: 8px;
                border: 1px solid #3d3d3d;
            }
            QListWidget::item {
                color: #e0e0e0;
                padding: 12px 10px;
                border-radius: 6px;
                margin: 2px 4px;
            }
            QListWidget::item:hover {
                background: #353535;
            }
            QListWidget::item:selected {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 rgba(74, 158, 255, 0.2),
                    stop:1 rgba(72, 136, 255, 0.2));
                color: #ff7f11;
                border: 1px solid #ff7f11;
            }
        ''')
        hbox.addWidget(self.templates_list)

        stages_group = QtWidgets.QGroupBox('Stages')
        sg_layout = QtWidgets.QVBoxLayout()
        self.chk_pre = QtWidgets.QCheckBox('preprocess')
        self.chk_proc = QtWidgets.QCheckBox('process')
        self.chk_post = QtWidgets.QCheckBox('postprocess')
        for cb in (self.chk_pre, self.chk_proc, self.chk_post):
            cb.setChecked(True)
            sg_layout.addWidget(cb)
        stages_group.setLayout(sg_layout)
        hbox.addWidget(stages_group)

        layout.addLayout(hbox)

        self.run_btn = QtWidgets.QPushButton('Run Selected Template')
        self.run_btn.setMinimumHeight(50)
        self.run_btn.setStyleSheet('''
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #ff9a3c,
                    stop:1 #ff6a00);
                color: white;
                font-weight: 600;
                font-size: 13pt;
                padding: 12px 30px;
                border-radius: 12px;
                border: none;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #ffaa3c,
                    stop:1 #ff7a00);
                padding: 12px 32px;
            }
            QPushButton:pressed {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #ff8a2c,
                    stop:1 #ff5a00);
                padding: 12px 30px;
            }
        ''')
        layout.addWidget(self.run_btn)

        # subtle shadow on list and run button
        try:
            shadow = QtWidgets.QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(12)
            shadow.setOffset(0, 3)
            self.templates_list.setGraphicsEffect(shadow)
            btn_shadow = QtWidgets.QGraphicsDropShadowEffect(self)
            btn_shadow.setBlurRadius(18)
            btn_shadow.setOffset(0, 6)
            self.run_btn.setGraphicsEffect(btn_shadow)
        except Exception:
            pass

        # Bottom status bar: progress, ETA and stop button
        bottom_h = QtWidgets.QHBoxLayout()
        self.progress = QtWidgets.QProgressBar()
        self.progress.setMinimum(0)
        self.progress.setMaximum(100)
        self.progress.setValue(0)
        self.progress.setTextVisible(True)
        bottom_h.addWidget(self.progress, stretch=1)

        self.eta_label = QtWidgets.QLabel('')
        bottom_h.addWidget(self.eta_label)

        self.stop_btn = QtWidgets.QPushButton('Stop')
        self.stop_btn.setEnabled(False)
        self.stop_btn.setStyleSheet('''
            QPushButton {
                background: #2d2d2d;
                color: #ff4a4a;
                font-weight: 600;
                padding: 8px 20px;
                border-radius: 8px;
                border: 1px solid #3d3d3d;
                min-width: 100px;
            }
            QPushButton:hover:enabled {
                background: #353535;
                border-color: #ff4a4a;
            }
            QPushButton:pressed:enabled {
                background: rgba(255, 74, 74, 0.1);
            }
            QPushButton:disabled {
                color: #666;
                background: #2a2a2a;
                border-color: #333;
            }
        ''')
        bottom_h.addWidget(self.stop_btn)

        layout.addLayout(bottom_h)

        self.log_output = QtWidgets.QTextEdit()
        self.log_output.setReadOnly(True)
        layout.addWidget(self.log_output, stretch=1)

        # Signals
        self.sequence_cb.currentTextChanged.connect(self._on_sequence_changed)
        self.shot_cb.currentTextChanged.connect(self._on_shot_changed)
        self.character_cb.currentTextChanged.connect(self._on_character_changed)
        self.run_btn.clicked.connect(self._on_run_clicked)
        self.stop_btn.clicked.connect(self._on_stop_clicked)

        # Timer for progress updates (based on elapsed vs timeout)
        self._progress_timer = QtCore.QTimer(self)
        self._progress_timer.setInterval(500)
        self._progress_timer.timeout.connect(self._update_progress)
        self._run_start_time = None
        self._run_timeout = None
        self._current_proc_container = None
        self._stop_requested = False
        # Progress tracking state
        self._stages_order = []
        self._stage_expected = {}
        self._stage_history = {}
        self._current_stage = None
        self._current_stage_start = None
        self._completed_expected = 0.0
        self._stage_frames_current = {}
        # history file path (can be overridden in settings via 'history_file')
        hist_setting = self.settings.get('history_file')
        if hist_setting:
            self._history_file = Path(hist_setting)
        else:
            self._history_file = Path(__file__).resolve().parents[2] / '.hython_history.json'
        # load history
        try:
            import json
            if self._history_file.exists():
                with self._history_file.open('r', encoding='utf-8') as fh:
                    self._stage_history = json.load(fh)
            else:
                self._stage_history = {}
        except Exception:
            self._stage_history = {}

    def _load_shots(self):
        shots_root = self.settings.get('project_shots_root')
        data = scan_shots_root(shots_root)
        self.shot_data = data
        self.sequence_cb.clear()
        self.sequence_cb.addItems(sorted(data.keys()))
        if self.sequence_cb.count():
            self.sequence_cb.setCurrentIndex(0)
            self._on_sequence_changed(self.sequence_cb.currentText())

        # load templates
        tpl_dir = Path(self.settings.get('templates_dir'))
        # optional mapping file (developer provides full paths -> nickname)
        aliases_file = Path(__file__).resolve().parents[2] / 'templates_aliases.json'
        aliases = {}
        try:
            import json
            if aliases_file.exists():
                with aliases_file.open('r', encoding='utf-8') as fh:
                    aliases = json.load(fh)
        except Exception:
            aliases = {}

        # normalize alias keys for robust matching (case/path-sep differences)
        # Also index by basename so aliases work whether path is drive-letter or UNC.
        try:
            norm_aliases = {}
            for k, v in aliases.items():
                try:
                    raw = str(k)
                    nk = os.path.normcase(os.path.normpath(raw))
                    norm_aliases[nk] = v
                    # also map resolved form (if possible) to support drive-letter <-> UNC differences
                    try:
                        rk = str(Path(raw).resolve(strict=False))
                        rk_n = os.path.normcase(os.path.normpath(rk))
                        norm_aliases[rk_n] = v
                    except Exception:
                        pass
                    # also map by basename as a forgiving fallback (may collide if duplicates exist)
                    try:
                        bn = os.path.basename(raw)
                        if bn:
                            norm_aliases[os.path.normcase(bn)] = v
                    except Exception:
                        pass
                except Exception:
                    norm_aliases[str(k)] = v
        except Exception:
            norm_aliases = {}

        self.templates_list.clear()
        if tpl_dir.exists():
            for p in sorted(tpl_dir.glob('*.hip')):
                full = str(p.resolve())
                # normalize full path for lookup
                try:
                    full_norm = os.path.normcase(os.path.normpath(full))
                except Exception:
                    full_norm = full

                # prefer alias by full normalized path (developer-provided), fall back to basename
                display = (
                    norm_aliases.get(full_norm)
                    or aliases.get(full)
                    or norm_aliases.get(os.path.normcase(p.name))
                    or aliases.get(p.name)
                    or p.name
                )
                item = QtWidgets.QListWidgetItem(display)
                # store real path in item data (UserRole)
                item.setData(QtCore.Qt.UserRole, full)
                # show real path as tooltip so users can inspect it
                item.setToolTip(full)
                self.templates_list.addItem(item)

    def _on_sequence_changed(self, seq_name):
        self.shot_cb.blockSignals(True)
        self.shot_cb.clear()
        seq = self.shot_data.get(seq_name, {})
        shots = seq.get('shots', {})
        self.shot_cb.addItems(sorted(shots.keys()))
        self.shot_cb.blockSignals(False)
        if self.shot_cb.count():
            self.shot_cb.setCurrentIndex(0)
            self._on_shot_changed(self.shot_cb.currentText())

    def _on_shot_changed(self, shot_name):
        seq = self.sequence_cb.currentText()
        shot_info = self.shot_data.get(seq, {}).get('shots', {}).get(shot_name, {})
        chars = shot_info.get('characters')
        self.character_cb.clear()
        self.version_cb.clear()
        if chars is None:
            # no characters: versions may be in shot_info['versions']
            versions = shot_info.get('versions', [])
            self.character_cb.setEnabled(False)
            self.version_cb.addItems(sorted(versions))
            # select latest version (assume sorting puts latest last)
            if self.version_cb.count():
                self.version_cb.setCurrentIndex(self.version_cb.count() - 1)
            # No HIP version input in UI; nothing to prefill
        else:
            self.character_cb.setEnabled(True)
            self.character_cb.addItems(sorted(chars.keys()))
            if self.character_cb.count():
                self.character_cb.setCurrentIndex(0)
                self._on_character_changed(self.character_cb.currentText())
                # No HIP version input in UI; skip prefill

    def _on_character_changed(self, char_name):
        seq = self.sequence_cb.currentText()
        shot = self.shot_cb.currentText()
        shot_info = self.shot_data.get(seq, {}).get('shots', {}).get(shot, {})
        chars = shot_info.get('characters') or {}
        versions = chars.get(char_name, [])
        self.version_cb.clear()
        # Add versions and select latest
        self.version_cb.addItems(sorted(versions))
        if self.version_cb.count():
            # select latest version (assume sorting puts latest last)
            self.version_cb.setCurrentIndex(self.version_cb.count() - 1)
        # No HIP version input in UI; nothing to prefill

    def _append_log(self, text: str):
        try:
            self.log_output.moveCursor(QtGui.QTextCursor.End)
        except Exception:
            pass
        self.log_output.insertPlainText(text)
        self.log_output.ensureCursorVisible()

    def _on_run_clicked(self):
        sel = self.templates_list.selectedItems()
        if not sel:
            self._append_log('No template selected.\n')
            return
        # read stored full path from item data (developer provides full path in aliases json)
        item = sel[0]
        hip_path = item.data(QtCore.Qt.UserRole) or item.text()
        stages = []
        if self.chk_pre.isChecked():
            stages.append('preprocess')
        if self.chk_proc.isChecked():
            stages.append('process')
        if self.chk_post.isChecked():
            stages.append('postprocess')

        hython_exe = self.settings.get('hython_executable')
        runner_script = str((Path(__file__).resolve().parents[2] / 'hython_script' / 'run_nodes.py'))
        timeout = int(self.settings.get('hython_timeout_seconds', 1800))

        # Save template into shot's user hip folder and rename to shot name
        try:
            dest_hip = self._save_template_to_shot(hip_path)
        except Exception as e:
            self._append_log(f"Failed to save template to shot folder: {e}\n")
            return

        # If dry-run is enabled, do not actually run Hython — just log what would happen.
        dry = bool(self.settings.get('dry_run', False))
        if dry:
            self._append_log(f"[dry-run] Skipping Hython execution. Would run stages: {stages} on {dest_hip}\n")
            return

        # Determine USD cache path for the selected animation version (optional)
        usd_path = None
        try:
            shots_root = Path(self.settings.get('project_shots_root'))
            sequence = self.sequence_cb.currentText()
            shot = self.shot_cb.currentText()
            version = self.version_cb.currentText()
            # determine character selection (may be disabled)
            char = None
            try:
                if self.character_cb.isEnabled():
                    c = self.character_cb.currentText()
                    if c:
                        char = str(c).replace(' ', '_')
            except Exception:
                char = None
            if version:
                # animation path: shots_root/sequence/shot/publish/animation/[char]/version
                anim_base = shots_root / sequence / shot / 'publish' / 'animation'
                if char:
                    version_dir = anim_base / char / version
                else:
                    version_dir = anim_base / version

                if version_dir.exists():
                    # Find first USD file under the version directory (recursive)
                    for ext in ('*.usd', '*.usda', '*.usdc'):
                        matches = list(version_dir.rglob(ext))
                        if matches:
                            usd_path = str(matches[0])
                            break
                else:
                    self._append_log(f"Animation version directory not found: {version_dir}\n")
        except Exception as e:
            self._append_log(f"Error locating USD cache: {e}\n")

        # prepare a container to receive the subprocess object so Stop can kill it
        proc_container = {}
        self._current_proc_container = proc_container
        self._stop_requested = False

        # start progress timer
        self._run_start_time = __import__('time').time()
        self._run_timeout = timeout
        # enable stop button and progress
        self.stop_btn.setEnabled(True)
        if timeout is None or timeout <= 0:
            # indeterminate
            self.progress.setRange(0, 0)
            self.eta_label.setText('ETA: unknown')
        else:
            self.progress.setRange(0, 100)
            self.progress.setValue(0)
            self.eta_label.setText('ETA: calculating...')

        # initialize progress tracking for these stages
        self._init_progress_for_stages(stages, timeout)
        self._progress_timer.start()

        t = threading.Thread(target=self._run_worker, args=(hython_exe, str(dest_hip), runner_script, stages, timeout, usd_path, proc_container), daemon=True)
        t.start()

    def _save_template_to_shot(self, template_path: str) -> Path:
        """Copy selected template into the shot's CFX/houdini folder with username and rename to shot name."""
        shots_root = Path(self.settings.get('project_shots_root'))
        sequence = self.sequence_cb.currentText()
        shot = self.shot_cb.currentText()
        if not sequence or not shot:
            raise ValueError('Sequence or shot not selected')

        # Get current username from system and convert dots to underscores
        username = getpass.getuser().replace('.', '_')

        # Build base path: shots_root/sequence/shot/CFX/houdini/username
        user_dir = shots_root / sequence / shot / 'CFX' / 'houdini' / username
        
        # Create standard Houdini workflow folders
        folders = ['hip', 'flipbook', 'geo', 'renders',]
        for folder in folders:
            (user_dir / folder).mkdir(parents=True, exist_ok=True)
            
        # Place .hip files in the hip subfolder
        dest_dir = user_dir / 'hip'

        dest_dir.mkdir(parents=True, exist_ok=True)
        
        # Get template name without extension and path
        template_name = Path(template_path).stem

        # Determine character name if present (insert between shot and template name)
        char = None
        try:
            if self.character_cb.isEnabled():
                c = self.character_cb.currentText()
                if c:
                    # sanitize spaces
                    char = str(c).replace(' ', '_')
        except Exception:
            char = None

        # Determine hip file version automatically (do not show on UI)
        version = self._compute_next_hip_version(dest_dir, shot, template_name, char)

        if char:
            dest_hip = dest_dir / f"{shot}_{char}_{template_name}_{version}.hip"
        else:
            dest_hip = dest_dir / f"{shot}_{template_name}_{version}.hip"

        dry = bool(self.settings.get('dry_run', False))
        if dry:
            self._append_log(f"[dry-run] would copy {template_path} -> {dest_hip}\n")
        else:
            self._append_log(f"Copying template {template_path} -> {dest_hip}\n")
            shutil.copy2(template_path, dest_hip)
            self._append_log(f"Saved template to {dest_hip}\n")

        return dest_hip

    def _run_worker(self, hython_exe, hip_path, runner_script, stages, timeout, usd_path=None, proc_container=None):
        def on_log(line):
            self.log_emitter.line.emit(line)

        try:
            from .hython_runner import run_template
            run_template(hython_exe, hip_path, runner_script, stages, on_log, timeout=timeout, usd_path=usd_path, proc_container=proc_container)
        except Exception as e:
            self.log_emitter.line.emit(f"Error launching Hython: {e}\n")
        finally:
            # process finished or errored — stop progress timer and reset UI
            QtCore.QMetaObject.invokeMethod(self, '_on_process_finished', QtCore.Qt.QueuedConnection)

    def _init_progress_for_stages(self, stages, timeout):
        """Initialize expected durations for the given stages using history or fallbacks."""
        import statistics
        self._stages_order = list(stages)
        # load expected durations from history averages if available
        self._stage_expected = {}
        defaults = []
        for s in self._stages_order:
            # history stores per-frame durations for each stage
            hist = self._stage_history.get(s) or []
            try:
                vals = [float(x) for x in hist]
                if vals:
                    avg = statistics.mean(vals)
                else:
                    avg = None
            except Exception:
                avg = None
            # store per-frame average (not total)
            self._stage_expected[s] = float(avg) if avg is not None else None
            defaults.append(self._stage_expected[s])

        # fallback: distribute timeout equally or use 30s per stage
        for s in self._stages_order:
            # _stage_expected holds per-frame seconds if available; if missing, set a per-frame fallback
            if self._stage_expected.get(s) is None:
                # fallback per-frame: if timeout known, distribute equally by frames later; use 1s/frame as default
                self._stage_expected[s] = 1.0

        # compute totals
        self._completed_expected = 0.0
        self._current_stage = None
        self._current_stage_start = None

    def _compute_total_expected(self):
        """Compute total expected seconds for the remaining stages using known per-frame averages and current run frames."""
        total = 0.0
        for s in self._stages_order:
            frames = self._stage_frames_current.get(s)
            pf = self._stage_expected.get(s, 1.0)
            if frames is None:
                # unknown frames: assume 1 frame
                total += pf * 1
            else:
                total += pf * frames
        return total

    @QtCore.pyqtSlot(str)
    def _handle_log_line(self, line: str):
        # Parse stage tokens printed by the runner script
        try:
            text = line.strip()
            # STAGE_START: name
            if text.startswith('STAGE_START:'):
                parts = text.split(':', 1)
                if len(parts) > 1:
                    stage = parts[1].strip()
                    if stage in self._stages_order:
                        self._current_stage = stage
                        self._current_stage_start = __import__('time').time()
                        # log
                        # ensure progress updates reflect new stage
            elif text.startswith('STAGE_INFO:'):
                # e.g. STAGE_INFO: process frames=120
                import re
                m = re.search(r"STAGE_INFO:\s*(\w+)\s+frames=(\d+)", text)
                if m:
                    stage = m.group(1)
                    frames = int(m.group(2))
                    self._stage_frames_current[stage] = frames
                    # recompute totals when frame info arrives
                    # nothing else to do here
            elif text.startswith('STAGE_DONE:'):
                # parse payload like: "process ok duration=12.345 frames=120"
                import re
                parts = text.split(':', 1)
                if len(parts) > 1:
                    payload = parts[1].strip()
                    # payload may start with 'stage ...' but our runner prints stage first only in some cases
                    # try to extract duration and frames
                    m = re.search(r"(\w+)\s+(ok|error)\s+duration=([0-9\.]+)\s+frames=(\d+)", payload)
                    if m:
                        stage = m.group(1)
                        status = m.group(2)
                        duration = float(m.group(3))
                        frames = int(m.group(4))
                        # record per-frame duration in history
                        try:
                            per_frame = duration / max(1, frames)
                            lst = list(self._stage_history.get(stage) or [])
                            lst.append(per_frame)
                            lst = lst[-10:]
                            self._stage_history[stage] = lst
                            # save file
                            import json
                            with self._history_file.open('w', encoding='utf-8') as fh:
                                json.dump(self._stage_history, fh)
                        except Exception:
                            pass
                        # mark stage completed expected
                        # ensure we have frames recorded for this stage
                        self._stage_frames_current[stage] = frames
                        self._completed_expected += (self._stage_expected.get(stage, 1.0) * frames)
                        # clear current stage
                        if self._current_stage == stage:
                            self._current_stage = None
                            self._current_stage_start = None
        except Exception:
            pass

    def _compute_next_hip_version(self, dest_dir: Path, shot: str, template_name: str, char: str | None = None) -> str:
        """Auto-increment HIP version based on existing files in dest_dir.

        Looks for files like: {shot}[_{char}]_{template_name}_vNNN.hip and returns next v### string.
        """
        pattern_parts = [re.escape(shot)]
        if char:
            pattern_parts.append(re.escape(char))
        pattern_parts.append(re.escape(template_name))
        # pattern ends with _v###.hip
        pattern = r"^" + r"_".join(pattern_parts) + r"_v(\d{3})\.hip$"

        max_v = 0
        try:
            for p in dest_dir.iterdir():
                if not p.is_file():
                    continue
                m = re.match(pattern, p.name)
                if m:
                    try:
                        vnum = int(m.group(1))
                        if vnum > max_v:
                            max_v = vnum
                    except Exception:
                        continue
        except FileNotFoundError:
            # dest_dir may not exist yet
            max_v = 0

        next_v = max_v + 1
        return f"v{next_v:03d}"

    @QtCore.pyqtSlot()
    def _on_process_finished(self):
        self._progress_timer.stop()
        self.stop_btn.setEnabled(False)
        try:
            self.progress.setRange(0, 100)
            if self._stop_requested:
                self.progress.setValue(0)
                self.eta_label.setText('Interrupted')
                # Show interrupted message box
                msg = QtWidgets.QMessageBox()
                msg.setWindowTitle('Interrupted')
                msg.setText('Template running was interrupted.')
                msg.setIcon(QtWidgets.QMessageBox.Warning)
            else:
                self.progress.setValue(100)
                self.eta_label.setText('Completed')
                # Show completion message box
                msg = QtWidgets.QMessageBox()
                msg.setWindowTitle('Completed')
                msg.setText('Template running completed successfully.')
                msg.setIcon(QtWidgets.QMessageBox.Information)
            
            msg.setStyleSheet('''
                QMessageBox {
                    background: #2d2d2d;
                }
                QMessageBox QLabel {
                    color: #e0e0e0;
                }
                QPushButton {
                    background: #393939;
                    color: #e0e0e0;
                    border: 1px solid #ff7f11;
                    border-radius: 6px;
                    padding: 6px 20px;
                }
                QPushButton:hover {
                    background: #454545;
                    border-color: #ff9a3c;
                }
            ''')
            msg.exec_()
        except Exception:
            pass
        # clear current proc container
        self._current_proc_container = None
        self._run_start_time = None
        self._run_timeout = None
        self._stop_requested = False

    def _update_progress(self):
        # Update progress bar based on elapsed time vs timeout
        if not self._run_start_time:
            return
        import time
        elapsed = time.time() - self._run_start_time

        # Prefer stage-based per-frame estimates when available
        try:
            total_expected = self._compute_total_expected()
            if total_expected <= 0:
                raise Exception("no expected")

            # compute elapsed in current stage
            elapsed_current = 0.0
            if self._current_stage and self._current_stage_start:
                elapsed_current = time.time() - self._current_stage_start
                # cap by expected for current stage
                frames = self._stage_frames_current.get(self._current_stage)
                pf = self._stage_expected.get(self._current_stage, 1.0)
                expected_current = pf * (frames if frames is not None else 1)
                if elapsed_current > expected_current:
                    elapsed_current = expected_current

            completed = self._completed_expected
            numerator = completed + elapsed_current
            pctf = min(max(numerator / total_expected, 0.0), 1.0)
            pct = int(pctf * 100)
            self.progress.setRange(0, 100)
            self.progress.setValue(pct)
            remaining = max(int(total_expected - numerator), 0)
            self.eta_label.setText(f'ETA: {self._format_eta(remaining)}')
        except Exception:
            # fallback to timeout-based/indeterminate behavior
            if self._run_timeout and self._run_timeout > 0:
                pct = min(int((elapsed / float(self._run_timeout)) * 100), 100)
                self.progress.setRange(0, 100)
                self.progress.setValue(pct)
                remaining = max(int(self._run_timeout - elapsed), 0)
                self.eta_label.setText(f'ETA: {self._format_eta(remaining)}')
            else:
                # indeterminate
                self.progress.setRange(0, 0)
                self.eta_label.setText('ETA: unknown')

        # If proc exists and finished, stop
        try:
            pc = self._current_proc_container
            if pc and 'proc' in pc:
                proc = pc['proc']
                if proc.poll() is not None and not self._stop_requested:
                    # Only call if not already stopping (avoid double popup)
                    self._on_process_finished()
        except Exception:
            pass

    def _format_eta(self, seconds: int) -> str:
        """Format seconds into human readable ETA like '2 hrs and 15 mins'."""
        try:
            s = int(seconds)
        except Exception:
            return 'unknown'
        if s <= 0:
            return 'less than a minute'
        hours = s // 3600
        mins = (s % 3600) // 60
        if hours > 0:
            hr_label = 'hr' if hours == 1 else 'hrs'
            if mins > 0:
                min_label = 'min' if mins == 1 else 'mins'
                return f"{hours} {hr_label} and {mins} {min_label}"
            else:
                return f"{hours} {hr_label}"
        else:
            # less than 1 hour
            if mins <= 0:
                return 'less than a minute'
            min_label = 'min' if mins == 1 else 'mins'
            return f"{mins} {min_label}"

    def _on_stop_clicked(self):
        # User requested stop; try to kill the subprocess
        self._stop_requested = True
        try:
            pc = self._current_proc_container
            if pc and 'proc' in pc:
                proc = pc['proc']
                try:
                    proc.kill()
                    self._append_log('User requested stop: killed Hython process.\n')
                except Exception as e:
                    self._append_log(f'Failed to kill process: {e}\n')
        except Exception as e:
            self._append_log(f'Error while attempting to stop process: {e}\n')
        finally:
            # Ensure UI resets
            self._on_process_finished()
