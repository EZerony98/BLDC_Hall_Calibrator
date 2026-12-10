"""波形采集台配色。"""

PLOT_BACKGROUND = "#0b1726"
SIGNAL_COLORS = ("#54ccf0", "#ffbe76", "#c0a9fb")

ACQUISITION_QSS = """
QMainWindow, QWidget#CaptureView, QWidget#appShell {
    background: #0b1320;
}
QLabel {
    background: transparent;
    color: #e6eef8;
    font-size: 13px;
}
QLabel[role="title"] {
    font-size: 26px;
    font-weight: 700;
    color: #f2f7ff;
}
QLabel[role="section"] {
    font-size: 15px;
    font-weight: 650;
}
QLabel[role="muted"], QLabel[role="unit"] {
    color: #a2b4c9;
}
QLabel[role="measurement"] {
    font-size: 27px;
    font-weight: 650;
}
QLabel[role="channelValue"] { font-weight: 600; }
QLabel[role="signal0"] { color: #54ccf0; font-weight: 600; }
QLabel[role="signal1"] { color: #ffbe76; font-weight: 600; }
QLabel[role="signal2"] { color: #c0a9fb; font-weight: 600; }
QLabel#phasorValue { color: #69d5f3; }
QLabel#analysisNote[attention="true"] { color: #ffc481; }
QLabel#connectionBadge {
    color: #a2b4c9;
    background: #152335;
    border: 1px solid #2c415b;
    border-radius: 6px;
    padding: 7px 13px;
    font-weight: 650;
    min-width: 65px;
}
QLabel#connectionBadge[state="pending"] {
    color: #ffcf94;
    background: #32261c;
    border-color: #66462d;
}
QLabel#connectionBadge[state="live"] {
    color: #8cebd0;
    background: #12312f;
    border-color: #2b6259;
}
QLabel#connectionBadge[state="error"] {
    color: #ffb6b3;
    background: #3a212c;
    border-color: #784153;
}
QFrame[role="panel"] {
    background: #111e2e;
    border: 1px solid #25384e;
    border-radius: 8px;
}
QFrame[role="analysis"] {
    background: #0c1827;
    border: 1px solid #25384e;
    border-radius: 6px;
}
QFrame#signalDivider {
    color: #2a3c51;
}
QPushButton, QComboBox, QLineEdit {
    color: #e8f0fa;
    background: #1a2b40;
    border: 1px solid #34495f;
    border-radius: 5px;
    padding: 5px 12px;
    min-height: 25px;
    font-size: 13px;
}
QPushButton {
    font-weight: 600;
}
QPushButton:hover, QComboBox:hover { background: #233a52; }
QPushButton:focus, QComboBox:focus, QLineEdit:focus { border-color: #65d5f5; }
QPushButton#startButton {
    color: #071a27;
    background: #62cee9;
    border-color: #79daef;
}
QPushButton#startButton:hover { background: #91e4f4; }
QPushButton:disabled, QPushButton#startButton:disabled, QComboBox:disabled {
    color: #7b8fa6;
    background: #152437;
    border-color: #2a3b51;
}
QComboBox QAbstractItemView {
    color: #e8f0fa;
    background: #142338;
    selection-color: #ffffff;
    selection-background-color: #24536b;
}
"""
