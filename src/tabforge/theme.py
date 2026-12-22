"""Shared light workbench palette and native control styling."""
from PySide6.QtGui import QFont
from pathlib import Path


def apply_theme(window):
    window.setFont(QFont('Microsoft YaHei UI',10))
    arrow=(Path(__file__).resolve().parents[2]/'web/icons/chevron-down.svg').as_posix()
    window.setStyleSheet('''
        QMainWindow { background: #eef3f4; }
        QWidget { color: #283f48; }
        QMenuBar { background: #ffffff; padding: 4px 12px; border-bottom: 1px solid #e3ebed; }
        QMenuBar::item { padding: 5px 12px; border-radius: 5px; }
        QMenuBar::item:selected, QMenu::item:selected { background: #e7f4f1; color: #147766; }
        QMenu { background: white; border: 1px solid #dce7e8; padding: 6px; }
        QMenu::item { padding: 7px 24px; border-radius: 4px; }
        QToolBar { background: white; border: none; border-bottom: 1px solid #e3ebed; spacing: 5px; padding: 3px 12px; }
        QToolBar::separator { background: #dfe8ea; width: 1px; margin: 7px 8px; }
        QToolButton { border: none; background: transparent; border-radius: 6px; padding: 5px 10px; }
        QToolButton:hover { background: #edf5f4; }
        QToolButton:checked { background: #e0f2ed; color: #116c5b; }
        QToolButton[popupMode="2"] { padding-right: 18px; }
        QToolButton::menu-indicator { image:url("CHEVRON_PATH"); width:10px; height:7px; subcontrol-position:right center; right:4px; }
        QWidget#quickBar QPushButton { padding: 4px 9px; }
        QWidget#quickBar QComboBox { padding: 4px 7px; }
        QLabel#reviewReason { background: #fff3eb; color: #913e1d; padding: 8px; border-radius: 6px; }
        QLabel#brand { color: #147766; font-size: 18px; font-weight: 700; padding-right: 16px; }
        QPushButton { background: #ffffff; border: 1px solid #d6e2e4; border-radius: 7px; padding: 6px 12px; min-height: 20px; }
        QPushButton:hover { background: #f1f8f6; border-color: #93bdb4; }
        QPushButton:pressed, QPushButton:checked { background: #e0f2ed; border-color: #68aa9a; color: #116c5b; }
        QPushButton:disabled, QToolButton:disabled { color: #a1afb3; background: #f4f7f8; }
        QPushButton#recognize { background: #188773; color: white; border-color: #188773; font-weight: 600; }
        QPushButton#recognize:hover { background: #117763; }
        QPushButton#reviewNext { background: #fff5ec; border-color: #eed3b8; color: #914817; font-weight: 600; }
        QPushButton#reviewNext:hover { background: #ffe8d3; border-color: #dba577; }
        QWidget#quickBar { background: #eef3f4; }
        QLabel#sourceCanvas { background: #e6edef; color: #788f97; border: 1px solid #dce6e9; border-radius: 10px; }
        QWidget#inspector { background: #ffffff; border-left: 1px solid #dce7e9; }
        QWidget#propertyContent { background: #ffffff; }
        QLabel#noteTitle { color: #126c5c; font-weight: 600; padding: 4px 0 8px; }
        QLineEdit, QSpinBox, QComboBox { background: #ffffff; border: 1px solid #d7e3e5; border-radius: 6px; padding: 5px 7px; min-height: 20px; selection-background-color: #ccebe2; selection-color: #184b40; }
        QLineEdit:focus, QSpinBox:focus, QComboBox:focus { border: 1px solid #439c89; }
        QComboBox::drop-down, QSpinBox::up-button, QSpinBox::down-button { border: none; width: 18px; }
        QComboBox::down-arrow { image: url("CHEVRON_PATH"); width: 12px; height: 8px; }
        QGroupBox { background: #f7faf9; border: 1px solid #e1ebe8; border-radius: 8px; margin-top: 16px; padding: 12px 6px 6px; }
        QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; color: #52756c; }
        QCheckBox { spacing: 5px; padding: 3px 0; }
        QScrollArea, QListWidget, QTableWidget { background: #ffffff; border: 1px solid #e1e9eb; border-radius: 7px; }
        QListWidget::item { padding: 8px; border-bottom: 1px solid #f0f4f5; }
        QListWidget::item:selected { background: #e3f2ef; color: #176f5f; }
        QSplitter::handle { background: #eef3f4; }
        QSplitter::handle:horizontal { width: 9px; }
        QSplitter::handle:vertical { height: 8px; }
        QSplitter::handle:hover { background: #c9e0da; }
        QStatusBar { background: white; color: #6f868e; border-top: 1px solid #e1e9eb; padding: 3px 10px; }
        QStatusBar::item { border: none; }
        QProgressBar { border: 1px solid #e0eae7; border-radius: 6px; background: #edf4f1; color: #38665c; text-align: center; min-height: 20px; }
        QProgressBar::chunk { background: #a2d7c8; border-radius: 5px; }
        QSlider::groove:horizontal { height: 4px; background: #dce8e5; border-radius: 2px; }
        QSlider::handle:horizontal { background: #188773; width: 12px; margin: -4px 0; border-radius: 6px; }
        QScrollBar:vertical { background: #f3f7f8; width: 10px; margin: 0; }
        QScrollBar::handle:vertical { background: #c7d7da; min-height: 32px; border-radius: 5px; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        QToolTip { background: #ffffff; color: #344f59; border: 1px solid #d6e4e6; padding: 6px; }
    '''.replace('CHEVRON_PATH',arrow))
