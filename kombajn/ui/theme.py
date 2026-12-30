"""Kolory, ikony i arkusz stylów."""
from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

INK, MUTED, LINE, GROUND, SOFT = "#1B2420", "#55605A", "#D5DBD7", "#E9EDEA", "#F6F8F6"
YELLOW, YELLOW_EDGE, PALE, PALE_EDGE = "#F5BE1B", "#D9A300", "#FFF0BF", "#C99700"

ICONS = {
    'merge': 'M5 4h5v6l4 3v7M19 4h-5v6l-4 3',
    'split': 'M12 3v6M12 9l-6 5v6M12 9l6 5v6',
    'open': 'M3 7h6l2 2h10v10H3z',
    'save': 'M5 4h11l3 3v13H5zM8 4v5h7V4M8 20v-6h8v6',
    'undo': 'M9 7L4 12l5 5M4 12h10a5 5 0 0 1 0 10',
    'search': 'M11 4a7 7 0 1 0 0 14a7 7 0 0 0 0-14M16 16l5 5',
    'print': 'M7 9V4h10v5M7 17H4V9h16v8h-3M7 14h10v6H7z',
    'rotate': 'M19 12a7 7 0 1 1-2-5l2 2M19 4v5h-5',
    'crop': 'M7 3v14h14M3 7h14v14',
    'plus': 'M12 5v14M5 12h14',
    'trash': 'M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13',
    'extract': 'M6 3h8l4 4v5M6 3v18h6M14 18h7M18 15l3 3l-3 3',
    'text': 'M5 6V4h14v2M12 4v16M9 20h6',
    'image': 'M4 5h16v14H4zM4 16l5-5l4 4l3-3l4 4M15 9h1',
    'link': 'M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1',
    'bookmark': 'M7 4h10v16l-5-4l-5 4z',
    'water': 'M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z',
    'header': 'M4 4h16v16H4zM4 8h16M4 16h16',
    'num': 'M5 4h14v16H5zM10 16h4M12 16v-4l-1 1',
    'mark': 'M4 20h16M7 15l8-10l4 3l-8 9H7z',
    'note': 'M4 5h16v11h-9l-4 4v-4H4z',
    'shape': 'M4 4h9v9H4zM16 11a5 5 0 1 1-5 5',
    'pen': 'M4 20l1-5L16 4l4 4L9 19z',
    'stamp': 'M9 4h6l-1 8h5v4H5v-4h5zM5 20h14',
    'form': 'M4 5h16v5H4zM4 14h6v6H4zM13 17h7',
    'check': 'M4 4h16v16H4zM8 12l3 3l5-6',
    'list': 'M4 5h16v6H4zM14 7l2 2l2-2M6 15h12M6 19h12',
    'flat': 'M4 14l8 4l8-4M12 4v9M9 10l3 3l3-3',
    'sign': 'M3 17c4-12 7-12 6-5c-1 6 3 1 5-1c1 3 3 3 7 2M3 21h18',
    'cert': 'M5 4h14v11H5zM9 8h6M9 11h3M15 15v6l2-1l2 1v-6',
    'lock': 'M6 11h12v9H6zM9 11V8a3 3 0 0 1 6 0v3',
    'redact': 'M4 6h16M4 10h5M4 18h10M11 9h9v5h-9z',
    'meta': 'M6 3h8l4 4v14H6zM9 12l6 6M15 12l-6 6',
    'ocr': 'M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M8 9h8M8 12h8M8 15h5',
    'zip': 'M12 3v6M9 6l3 3l3-3M12 21v-6M9 18l3-3l3 3M5 12h14',
    'toimg': 'M5 4h9v7H5zM12 13h8v7h-8zM8 14v3h2',
    'topdf': 'M4 4h8v7H4zM14 8h6v12h-9v-6',
    'copytext': 'M6 4h12v16H6zM9 8h6M9 12h6M9 16h3',
    'grab': 'M4 5h16v10H4zM12 13v8M9 18l3 3l3-3',
    'batch': 'M8 4h12v12H8zM4 8v12h12',
    'edit': 'M4 6h10M9 6v12M14 19l6-7l-2-2l-6 7v2z',
    'hand': 'M6 4l12 7l-5 1l3 6l-2 1l-3-6l-4 4z',
    'up': 'M12 19V5M6 11l6-6l6 6',
    'down': 'M12 5v14M6 13l6 6l6-6',
    'x': 'M6 6l12 12M18 6L6 18',
    'redo': 'M15 7l5 5l-5 5M20 12H10a5 5 0 0 0 0 10',
    'cut': 'M8 17L18 4M16 17L6 4M6 17a2.5 2.5 0 1 0 .1 0M18 17a2.5 2.5 0 1 0 .1 0',
    'minus': 'M5 12h14',
    'left': 'M15 5l-7 7l7 7',
    'right': 'M9 5l7 7l-7 7',
    'saveas': 'M5 4h11l3 3v5M5 4v16h6M8 4v5h7V4M14 20l1-4l5-5l3 3l-5 5z',
    'home': 'M4 11l8-7l8 7v9H4z',
    'width': 'M3 12h18M7 8l-4 4l4 4M17 8l4 4l-4 4M3 5v3M21 5v3M3 16v3M21 16v3',
    'fit': 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5',
}

@lru_cache(maxsize=None)
def pixmap(name: str, size: int, color: str = INK, dpr: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round"><path d="{ICONS[name]}"/></svg>')
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def icon(name: str, size: int = 20, color: str = INK) -> QIcon:
    ic = QIcon(pixmap(name, size, color))
    ic.addPixmap(pixmap(name, size, "#9AA39E"), QIcon.Mode.Disabled)
    return ic


def app_icon() -> QIcon:
    ic = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(s, s)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(YELLOW))
        p.drawRoundedRect(QRectF(0, 0, s, s), s * .16, s * .16)
        p.drawPixmap(QRectF(s * .12, s * .12, s * .76, s * .76), pixmap("merge", s, INK, 2.0), QRectF(0, 0, s * 2, s * 2))
        p.end()
        ic.addPixmap(pm)
    return ic


STYLE = f"""
* {{ font-family: "Segoe UI Variable Text", "Segoe UI", "Liberation Sans", sans-serif; font-size: 14px; color: {INK}; }}
QMainWindow, QDialog, #ground, #ground > QWidget#body {{ background: {GROUND}; }}
QToolTip {{ background: {INK}; color: white; border: 0; padding: 5px 7px; }}
#header {{ background: {INK}; }}
#logo {{ color: white; background: transparent; border: 0; font-weight: 700; font-size: 15px; padding: 0 10px; }}
#logo:hover {{ background: #34403A; }}
#header QTabBar {{ background: transparent; border: 0; }}
#header QTabBar::tab {{ background: #34403A; color: white; padding: 0 12px; height: 34px; margin: 6px 3px 0 0;
  border-top-left-radius: 6px; border-top-right-radius: 6px; max-width: 260px; }}
#header QTabBar::tab:selected {{ background: white; color: {INK}; font-weight: 600; }}
#finder {{ background: #34403A; color: white; border: 1px solid #4A5850; border-radius: 6px; padding: 0 10px; min-height: 30px;
  placeholder-text-color: #C6D0CA; }}
#finder:focus {{ border-color: {YELLOW}; }}
#bar, #panel, #card, #status, #list {{ background: white; }}
#bar {{ border-bottom: 1px solid {LINE}; }}
#tools {{ background: {SOFT}; border-bottom: 1px solid {LINE}; }}
#panel {{ border-left: 1px solid {LINE}; }}
QWidget#files, QScrollArea#files {{ background: white; }}
#filerow {{ background: {SOFT}; border: 1px solid {LINE}; border-radius: 6px; }}
QPushButton#filename {{ text-align: left; border: 0; background: transparent; padding: 0 2px; min-height: 22px; }}
QPushButton#filename:hover {{ color: #1F6FB2; }}
#pick {{ background: white; border-top: 1px solid {LINE}; }}
#status {{ border-top: 1px solid {LINE}; }}
#status QLabel, #muted {{ color: {MUTED}; }}
#card {{ border: 1px solid {LINE}; border-radius: 8px; }}
#h1 {{ font-size: 28px; font-weight: 650; }} #h2 {{ font-size: 21px; font-weight: 650; }} #h3 {{ font-size: 16px; font-weight: 600; }}
QPushButton {{ background: white; border: 1px solid #AEB8B2; border-radius: 6px; padding: 0 14px; min-height: 34px; font-weight: 600; }}
QPushButton:hover {{ background: {SOFT}; border-color: #87938D; }} QPushButton:pressed {{ background: {GROUND}; }}
QPushButton:disabled {{ color: #7C8781; background: {SOFT}; border-color: {LINE}; }}
QPushButton:focus, QToolButton:focus {{ border: 2px solid #1F6FB2; }}
QPushButton#primary {{ background: {YELLOW}; border-color: {YELLOW_EDGE}; }}
QPushButton#primary:hover {{ background: #FFCC33; }}
QPushButton#primary:disabled {{ background: #EFE6C8; color: #766F57; border-color: #DDD2AC; }}
#rail {{ background: white; border-right: 1px solid {LINE}; }}
#rail QPushButton {{ text-align: left; padding: 0 8px; min-height: 38px; border-color: transparent; background: transparent; font-weight: 500; }}
#rail QPushButton:hover {{ background: {GROUND}; }}
#rail QPushButton:checked {{ background: {PALE}; border-color: {PALE_EDGE}; font-weight: 700; }}
#rail QPushButton:disabled {{ color: #7C8781; background: transparent; }}
#rail QPushButton:focus {{ border: 2px solid #1F6FB2; }}
#rail QPushButton#main {{ background: {YELLOW}; border-color: {YELLOW_EDGE}; font-size: 15px; font-weight: 650; min-height: 46px; }}
#rail QPushButton#main:hover {{ background: #FFCC33; }}
#rail QPushButton#main:checked {{ border: 2px solid {INK}; }}
QPushButton#drop {{ background: white; border: 3px dashed #87938D; border-radius: 14px; padding: 0; font-weight: 400; }}
QPushButton#drop:hover {{ background: {SOFT}; border-color: {PALE_EDGE}; }}
QPushButton#drop:focus {{ border: 3px dashed #1F6FB2; }}
QPushButton#drop[over="true"] {{ background: {PALE}; border: 3px solid {PALE_EDGE}; }}
QPushButton#recent {{ text-align: left; border: 0; border-top: 1px solid #E6EAE7; border-radius: 0; padding: 0; min-height: 46px; font-weight: 400; }}
QPushButton#choice {{ text-align: left; min-height: 38px; }}
QPushButton#choice:checked {{ background: {PALE}; border-color: {PALE_EDGE}; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 6px; padding: 5px 8px; }}
QToolButton:hover {{ background: #E3E8E5; }} QToolButton:checked {{ background: {PALE}; border-color: {PALE_EDGE}; }}
QToolButton:disabled {{ color: #7C8781; }}
QToolButton#tab {{ border: 0; border-bottom: 3px solid transparent; border-radius: 0; font-size: 15px; padding: 0 6px; min-height: 42px; }}
QToolButton#tab:hover {{ background: {SOFT}; }}
QToolButton#tab:checked {{ background: transparent; border-bottom: 3px solid {PALE_EDGE}; font-weight: 700; }}
QLineEdit, QPlainTextEdit {{ background: white; border: 1px solid #87938D; border-radius: 5px; padding: 0 8px; min-height: 32px; selection-background-color: #1F6FB2; selection-color: white; }}
QLineEdit:focus, QPlainTextEdit:focus {{ border: 2px solid #1F6FB2; }}
QPlainTextEdit {{ padding: 4px; }}
QScrollBar:vertical {{ background: transparent; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 0; }}
QScrollBar::handle {{ background: #AEB8B2; border-radius: 4px; margin: 2px; min-height: 36px; min-width: 36px; }}
QScrollBar::handle:hover {{ background: #87938D; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }} QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QTabWidget::pane {{ border: 0; }} QTabWidget > QTabBar::tab {{ background: {GROUND}; padding: 7px 9px; border: 0; border-bottom: 2px solid transparent; }}
QTabWidget > QTabBar::tab:selected {{ background: {SOFT}; border-bottom: 2px solid {PALE_EDGE}; font-weight: 600; }}
QComboBox QAbstractItemView {{ background: white; selection-background-color: {PALE}; selection-color: {INK}; outline: 0; }}
QListWidget, QTreeWidget, QGraphicsView, QScrollArea {{ border: 0; background: {GROUND}; outline: 0; }}
QListWidget#list, QTreeWidget#list {{ background: {SOFT}; }}
QListWidget#thumbs::item {{ border: 2px solid transparent; border-radius: 6px; padding: 4px; color: {INK}; }}
QListWidget#thumbs::item:selected {{ background: {PALE}; border: 2px solid {PALE_EDGE}; color: {INK}; }}
QTreeWidget::item {{ min-height: 28px; }} QTreeWidget::item:selected {{ background: {PALE}; color: {INK}; }}
QMenu {{ background: white; border: 1px solid {LINE}; padding: 4px; }} QMenu::item {{ padding: 7px 22px; }}
QMenu::item:selected {{ background: {PALE}; }}
QProgressBar {{ border: 1px solid {LINE}; border-radius: 4px; background: white; min-height: 14px; text-align: center; }}
QProgressBar::chunk {{ background: {YELLOW}; }}
"""
