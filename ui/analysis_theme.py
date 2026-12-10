# -*- coding: utf-8 -*-
"""工业深色高对比 QSS 全局样式表"""

INDUSTRIAL_DARK_QSS = """
QMainWindow, QWidget {
    background-color: #0b1018;
    color: #f1f5f9;
    font-family: "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 13px;
}
QFrame#Card {
    background-color: #141c28;
    border: 1px solid #26354a;
    border-radius: 10px;
}
QFrame#SubBox {
    background-color: #0d1420;
    border: 1px solid #223044;
    border-radius: 8px;
}
QPushButton {
    background-color: #2563eb;
    color: #ffffff;
    border: 1px solid #3b82f6;
    border-radius: 6px;
    padding: 7px 14px;
    font-weight: bold;
}
QPushButton:hover {
    background-color: #1d4ed8;
}
QPushButton:disabled {
    background-color: #1e293b;
    color: #64748b;
    border-color: #334155;
}
QPushButton#BtnSecondary {
    background-color: #1e293b;
    border: 1px solid #334155;
    color: #e2e8f0;
}
QPushButton#BtnSecondary:hover {
    background-color: #334155;
}
QPushButton#BtnSuccess {
    background-color: #059669;
    border: 1px solid #10b981;
}
QPushButton#BtnSuccess:hover {
    background-color: #047857;
}
QPushButton#BtnWarn {
    background-color: #b45309;
    border: 1px solid #f59e0b;
}
QLineEdit, QComboBox, QDoubleSpinBox, QSpinBox {
    background-color: #1c2738;
    color: #f8fafc;
    border: 1px solid #334155;
    border-radius: 6px;
    padding: 5px 10px;
    font-weight: bold;
}
QLineEdit:focus, QComboBox:focus {
    border: 1.5px solid #38bdf8;
}
QTabWidget::pane {
    border: 1px solid #26354a;
    background-color: #141c28;
    border-radius: 8px;
}
QTabBar::tab {
    background-color: #111824;
    color: #94a3b8;
    border: 1px solid #26354a;
    padding: 8px 18px;
    margin-right: 4px;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    font-weight: bold;
}
QTabBar::tab:selected {
    background-color: #1e293b;
    color: #38bdf8;
    border-bottom-color: #38bdf8;
}
QTableWidget {
    background-color: #0d131d;
    alternate-background-color: #131b28;
    gridline-color: #1e293b;
    border: 1px solid #26354a;
    border-radius: 6px;
    color: #e2e8f0;
}
QHeaderView::section {
    background-color: #162030;
    color: #94a3b8;
    padding: 6px;
    border: none;
    border-bottom: 1px solid #26354a;
    font-weight: bold;
}
"""
