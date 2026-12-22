"""Preferences, Welcome / How-to-use, and About dialogs."""
from __future__ import annotations

from dataclasses import replace

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QRadioButton, QScrollArea, QSlider, QVBoxLayout, QWidget,
)

from tangerine.config import CONFIG
from tangerine.core import deps
from tangerine.services import desktop_integration as di
from tangerine.settings import MODIFIER_LABELS, MODIFIERS, Settings
from tangerine.ui.icons import VectorIconEngine, app_icon, app_icon_pixmap
from tangerine.ui.theme import MODE_TITLES, TOKENS, get_app_stylesheet, mode_color, ui_font


def _section(title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Section")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(16, 14, 16, 14)
    lay.setSpacing(10)
    t = QLabel(title.upper())
    t.setObjectName("SectionTitle")
    lay.addWidget(t)
    return frame, lay


def _muted(text: str, hint: bool = False) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("HintLabel" if hint else "MutedLabel")
    lbl.setWordWrap(True)
    return lbl


def _kbd(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("Kbd")
    return lbl


class PreferencesDialog(QDialog):
    def __init__(self, settings: Settings, gestures_available: bool = True, gesture_error: str | None = None):
        super().__init__()
        self.settings = settings
        self.prefs = replace(settings.prefs)
        self.setWindowTitle(f"{CONFIG.APP_NAME} Preferences")
        self.setWindowIcon(app_icon())
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(get_app_stylesheet())
        self.resize(560, 680)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        body.setObjectName("Surface")
        col = QVBoxLayout(body)
        col.setContentsMargins(22, 20, 22, 12)
        col.setSpacing(14)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        title = QLabel("Preferences")
        title.setObjectName("TitleLabel")
        col.addWidget(title)

        # --- gestures ---------------------------------------------------------
        frame, lay = _section("Gestures")
        self.gestures = QCheckBox("Open wheels by tapping a key while dragging files")
        self.gestures.setChecked(self.prefs.gestures_enabled)
        lay.addWidget(self.gestures)
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.key_boxes: dict[str, QComboBox] = {}
        for row, mode in enumerate(("CONVERT", "TOOLS", "ACTIONS")):
            dot = QLabel("●")
            dot.setStyleSheet(f"color: {mode_color(mode).name()};")
            grid.addWidget(dot, row, 0)
            grid.addWidget(QLabel(f"{MODE_TITLES[mode]} wheel"), row, 1)
            box = QComboBox()
            for m in MODIFIERS:
                box.addItem(MODIFIER_LABELS[m], m)
            box.setCurrentIndex(MODIFIERS.index(self.prefs.key_for(mode)))
            box.currentIndexChanged.connect(self._validate_keys)
            self.key_boxes[mode] = box
            grid.addWidget(box, row, 2)
        grid.setColumnStretch(3, 1)
        lay.addLayout(grid)
        self.key_warning = _muted("")
        self.key_warning.setStyleSheet(f"color: {TOKENS.WARNING};")
        self.key_warning.setVisible(False)
        lay.addWidget(self.key_warning)
        if not gestures_available:
            warn = _muted(
                "Drag gestures need X11 or XWayland and aren't available in this session"
                + (f" ({gesture_error})" if gesture_error else "") + ". You can still open a wheel from "
                "the tray, from your file manager's right-click menu (Add to App Menu, below), or by binding "
                "a keyboard shortcut to:")
            warn.setStyleSheet(f"color: {TOKENS.WARNING};")
            lay.addWidget(warn)
            lay.addLayout(self._copy_row(f"{di.launch_command()} --summon convert"))
        else:
            lay.addWidget(_muted("Tip: bind a keyboard shortcut to “tangerine-linux --summon convert” to open a "
                                 "wheel without dragging, then drag files onto it.", hint=True))
        col.addWidget(frame)

        # --- saving -----------------------------------------------------------
        frame, lay = _section("Saving")
        self.place = QButtonGroup(self)
        beside = QRadioButton("Next to the original file")
        folder = QRadioButton("In this folder:")
        self.place.addButton(beside, 0)
        self.place.addButton(folder, 1)
        lay.addWidget(beside)
        row = QHBoxLayout()
        row.addWidget(folder)
        self.folder_edit = QLineEdit(self.prefs.output_folder)
        self.folder_edit.setPlaceholderText("Choose a folder…")
        row.addWidget(self.folder_edit, 1)
        pick = QPushButton("Choose…")
        pick.clicked.connect(self._choose_folder)
        row.addWidget(pick)
        lay.addLayout(row)
        (folder if self.prefs.output_mode == "folder" else beside).setChecked(True)
        self.replace = QCheckBox("Replace originals — move them to the Trash after converting")
        self.replace.setChecked(self.prefs.replace_originals)
        lay.addWidget(self.replace)
        lay.addWidget(_muted("Off by default: Tangerine saves a new copy and never overwrites a file.", hint=True))
        self.reveal = QCheckBox("Show results in the file manager when a job finishes")
        self.reveal.setChecked(self.prefs.reveal_after)
        lay.addWidget(self.reveal)
        col.addWidget(frame)

        # --- quality ----------------------------------------------------------
        frame, lay = _section("Quality")
        row = QHBoxLayout()
        row.addWidget(QLabel("JPG / WEBP / AVIF quality"))
        row.addStretch()
        self.q_value = QLabel(str(self.prefs.image_quality))
        self.q_value.setObjectName("ValueLabel")
        row.addWidget(self.q_value)
        lay.addLayout(row)
        self.quality = QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(50, 100)
        self.quality.setValue(self.prefs.image_quality)
        self.quality.valueChanged.connect(lambda v: self.q_value.setText(str(v)))
        lay.addWidget(self.quality)
        row = QHBoxLayout()
        row.addWidget(QLabel("PDF pages → images"))
        row.addStretch()
        self.dpi = QComboBox()
        for label, v in (("150 dpi · smaller", 150), ("200 dpi · balanced", 200), ("300 dpi · print", 300)):
            self.dpi.addItem(label, v)
        self.dpi.setCurrentIndex(max(0, [150, 200, 300].index(self.prefs.pdf_dpi)
                                     if self.prefs.pdf_dpi in (150, 200, 300) else 1))
        row.addWidget(self.dpi)
        lay.addLayout(row)
        col.addWidget(frame)

        # --- system -----------------------------------------------------------
        frame, lay = _section("System")
        self.autostart = QCheckBox("Start Open-Tangerine when I log in")
        self.autostart.setChecked(di.is_autostart_enabled())
        lay.addWidget(self.autostart)
        row = QHBoxLayout()
        self.launcher_status = _muted("")
        row.addWidget(self.launcher_status, 1)
        self.launcher_btn = QPushButton()
        self.launcher_btn.clicked.connect(self._install_launcher)
        row.addWidget(self.launcher_btn)
        self.remove_btn = QPushButton("Remove")
        self.remove_btn.setObjectName("GhostButton")
        self.remove_btn.clicked.connect(self._remove_launcher)
        row.addWidget(self.remove_btn)
        lay.addLayout(row)
        self._refresh_launcher()
        col.addWidget(frame)

        # --- components -------------------------------------------------------
        frame, lay = _section("Components")
        lay.addWidget(_muted("Tangerine uses these tools when they're installed. Slices that need a "
                             "missing tool are dimmed on the wheel.", hint=True))
        self.dep_grid = QGridLayout()
        self.dep_grid.setHorizontalSpacing(10)
        self.dep_grid.setVerticalSpacing(6)
        lay.addLayout(self.dep_grid)
        row = QHBoxLayout()
        row.addStretch()
        self.copy_missing = QPushButton("Copy install command")
        self.copy_missing.clicked.connect(self._copy_missing)
        recheck = QPushButton("Re-check")
        recheck.clicked.connect(self._refresh_deps)
        row.addWidget(self.copy_missing)
        row.addWidget(recheck)
        lay.addLayout(row)
        self._refresh_deps()
        col.addWidget(frame)
        col.addStretch()

        # --- footer -------------------------------------------------------------
        footer = QHBoxLayout()
        footer.setContentsMargins(22, 10, 22, 16)
        footer.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.save_btn = QPushButton("Save")
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._save)
        footer.addWidget(cancel)
        footer.addWidget(self.save_btn)
        outer.addLayout(footer)

    # ---------------------------------------------------------------- helpers
    def _copy_row(self, text: str) -> QHBoxLayout:
        row = QHBoxLayout()
        edit = QLineEdit(text)
        edit.setReadOnly(True)
        row.addWidget(edit, 1)
        btn = QPushButton("Copy")
        btn.clicked.connect(lambda: QGuiApplication.clipboard().setText(text))
        row.addWidget(btn)
        return row

    def _validate_keys(self) -> bool:
        chosen = [b.currentData() for b in self.key_boxes.values()]
        ok = len(set(chosen)) == 3
        self.key_warning.setText("" if ok else "Each wheel needs its own key.")
        self.key_warning.setVisible(not ok)
        self.save_btn.setEnabled(ok)
        return ok

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Save results in…", self.folder_edit.text())
        if folder:
            self.folder_edit.setText(folder)
            self.place.button(1).setChecked(True)

    def _refresh_launcher(self) -> None:
        installed = di.is_launcher_installed()
        if installed:
            self.launcher_status.setText("✓ In your app menu and in the right-click menu of Files, "
                                         "Nemo and Dolphin")
            self.launcher_btn.setText("Reinstall")
        else:
            self.launcher_status.setText("Add Open-Tangerine to your app menu and to the right-click menu "
                                         "of Files (Scripts), Nemo and Dolphin")
            self.launcher_btn.setText("Add to App Menu")
        self.launcher_status.setWordWrap(True)
        self.remove_btn.setVisible(installed)

    def _install_launcher(self) -> None:
        try:
            di.install_launcher()
        except OSError as e:
            self.launcher_status.setText(f"Couldn't install: {e}")
            return
        self._refresh_launcher()

    def _remove_launcher(self) -> None:
        try:
            di.uninstall_launcher()
        except OSError as e:
            self.launcher_status.setText(f"Couldn't remove: {e}")
            return
        self._refresh_launcher()

    def _refresh_deps(self) -> None:
        deps.refresh()
        while self.dep_grid.count():
            item = self.dep_grid.takeAt(0)
            if item and item.widget():
                item.widget().deleteLater()
        for r, dep in enumerate(deps.DEPENDENCIES.values()):
            ok = dep.available
            icon = QLabel()
            icon.setPixmap(VectorIconEngine.pixmap("CHECK" if ok else "ALERT", 16,
                                                   QColor(TOKENS.SUCCESS if ok else TOKENS.WARNING)))
            name = QLabel(dep.name)
            name.setFont(ui_font(9.5, QFont.Weight.DemiBold))
            purpose = _muted(dep.purpose)
            status = _muted("Installed" if ok else deps.install_command(dep, short=True), hint=ok)
            status.setToolTip("" if ok else deps.install_command(dep))
            status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.dep_grid.addWidget(icon, r, 0)
            self.dep_grid.addWidget(name, r, 1)
            self.dep_grid.addWidget(purpose, r, 2)
            self.dep_grid.addWidget(status, r, 3)
        self.dep_grid.setColumnStretch(2, 1)
        missing = [d for d in deps.DEPENDENCIES.values() if not d.available]
        self.copy_missing.setEnabled(bool(missing))

    def _copy_missing(self) -> None:
        missing = [d for d in deps.DEPENDENCIES.values() if not d.available]
        cmds = []
        system = [d for d in missing if not d.pip]
        if system:
            first = deps.install_command(system[0])
            prefix = first.rsplit(" ", 1)[0]
            cmds.append(prefix + " " + " ".join(deps.install_command(d).rsplit(" ", 1)[1] for d in system))
        cmds += [deps.install_command(d) for d in missing if d.pip]
        QGuiApplication.clipboard().setText(" && ".join(cmds))

    def _save(self) -> None:
        if not self._validate_keys():
            return
        p = self.prefs
        p.gestures_enabled = self.gestures.isChecked()
        p.convert_key = self.key_boxes["CONVERT"].currentData()
        p.tools_key = self.key_boxes["TOOLS"].currentData()
        p.actions_key = self.key_boxes["ACTIONS"].currentData()
        p.output_mode = "folder" if self.place.checkedId() == 1 and self.folder_edit.text().strip() else "beside"
        p.output_folder = self.folder_edit.text().strip()
        p.replace_originals = self.replace.isChecked()
        p.reveal_after = self.reveal.isChecked()
        p.image_quality = self.quality.value()
        p.pdf_dpi = int(self.dpi.currentData())
        try:
            di.set_autostart(self.autostart.isChecked())
        except OSError:
            pass
        self.settings.save(p)
        self.accept()


class WelcomeDialog(QDialog):
    """First-run welcome; also the tray's “How to Use”."""

    def __init__(self, settings: Settings, open_preferences=None):
        super().__init__()
        self.setWindowTitle(f"Welcome to {CONFIG.APP_NAME}")
        self.setWindowIcon(app_icon())
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(get_app_stylesheet())
        self.setMinimumWidth(560)
        prefs = settings.prefs

        lay = QVBoxLayout(self)
        lay.setContentsMargins(26, 24, 26, 20)
        lay.setSpacing(14)

        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(app_icon_pixmap(56))
        head.addWidget(logo)
        titles = QVBoxLayout()
        t = QLabel("Drag. Tap. Done.")
        t.setStyleSheet("font-size: 22px; font-weight: 800;")
        titles.addWidget(t)
        titles.addWidget(_muted("Convert, compress and act on files right under your cursor — "
                                "everything runs locally, nothing is uploaded."))
        head.addLayout(titles, 1)
        lay.addLayout(head)

        steps = QHBoxLayout()
        steps.setSpacing(8)
        for n, text in enumerate(("Start dragging files\nin your file manager",
                                  "Tap a key while\nstill dragging",
                                  "Drop on a slice — saved\nnext to the original"), start=1):
            card = QFrame()
            card.setObjectName("Section")
            c = QVBoxLayout(card)
            c.setContentsMargins(12, 10, 12, 10)
            num = QLabel(str(n))
            num.setStyleSheet(f"color: {TOKENS.ACCENT_CONVERT}; font-size: 18px; font-weight: 800;")
            c.addWidget(num)
            step = _muted(text)
            step.setWordWrap(False)
            c.addWidget(step)
            steps.addWidget(card, 1)
        lay.addLayout(steps)

        descriptions = {
            "CONVERT": "Change format — HEIC → JPG, MOV → MP4, DOCX → PDF, CSV → JSON…",
            "TOOLS": "Compress, resize, trim, merge & split PDFs, remove EXIF, OCR…",
            "ACTIONS": "Float on a shelf, copy or move, copy path, terminal, zip, SHA-256",
        }
        for mode in ("CONVERT", "TOOLS", "ACTIONS"):
            row = QFrame()
            row.setObjectName("Section")
            row.setStyleSheet(f"QFrame#Section {{ border-left: 3px solid {mode_color(mode).name()}; }}")
            r = QHBoxLayout(row)
            r.setContentsMargins(12, 8, 12, 8)
            r.setSpacing(10)
            kb = _kbd(MODIFIER_LABELS[prefs.key_for(mode)])
            kb.setFixedWidth(52)
            kb.setAlignment(Qt.AlignmentFlag.AlignCenter)
            r.addWidget(kb)
            name = QLabel(MODE_TITLES[mode])
            name.setFont(ui_font(10.5, QFont.Weight.Bold))
            name.setStyleSheet(f"color: {mode_color(mode).lighter(115).name()};")
            name.setFixedWidth(64)
            r.addWidget(name)
            r.addWidget(_muted(descriptions[mode]), 1)
            lay.addWidget(row)

        other = _muted(
            "Other ways in: your file manager's right-click menu (Preferences → Add to App Menu) · the tray icon · "
            "bind a shortcut to “tangerine-linux --summon convert”. On the wheel: ←→ to choose, "
            "Enter to run, Tab to switch wheels, Esc to close.", hint=True)
        lay.addWidget(other)

        missing = [d for d in deps.DEPENDENCIES.values() if not d.available]
        footer = QHBoxLayout()
        if missing:
            names = ", ".join(d.name for d in missing)
            note = _muted(f"Optional: install {names} to unlock more formats." if len(missing) == 1
                          else f"{len(missing)} optional components aren't installed: {names}.")
            note.setStyleSheet(f"color: {TOKENS.WARNING};")
            footer.addWidget(note, 1)
            if open_preferences is not None:
                btn = QPushButton("Set Up…")
                btn.clicked.connect(lambda: (self.accept(), open_preferences()))
                footer.addWidget(btn)
        else:
            footer.addStretch()
        go = QPushButton("Get Started")
        go.setObjectName("PrimaryButton")
        go.setDefault(True)
        go.clicked.connect(self.accept)
        footer.addWidget(go)
        lay.addLayout(footer)


HelpDialog = WelcomeDialog


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About {CONFIG.APP_NAME}")
        self.setWindowIcon(app_icon())
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowStaysOnTopHint)
        self.setStyleSheet(get_app_stylesheet())
        self.setFixedWidth(380)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 24, 24, 20)
        lay.setSpacing(8)
        icon = QLabel()
        icon.setPixmap(app_icon_pixmap(88))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(icon)
        title = QLabel(CONFIG.APP_NAME)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title.setStyleSheet(f"font-size: 20px; font-weight: 800; color: {TOKENS.ACCENT_CONVERT};")
        lay.addWidget(title)
        version = _muted(f"Version {CONFIG.VERSION} for Linux")
        version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(version)
        desc = _muted("An open-source, offline file converter and toolbox that lives under your cursor. "
                      "Inspired by Tangerine for Mac.")
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addSpacing(6)
        lay.addWidget(desc)
        lic = _muted("GPL-3.0 · Your files never leave this computer.", hint=True)
        lic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(lic)
        lay.addSpacing(10)
        close = QPushButton("Close")
        close.setObjectName("PrimaryButton")
        close.clicked.connect(self.accept)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(close)
        row.addStretch()
        lay.addLayout(row)
