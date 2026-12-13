"""Private, redistributable application font; never installs system fonts."""
import hashlib
import json
import os
from .core import ROOT

FONT_FAMILY = 'Noto Sans JP'
FONT_DIRECTORY = ROOT / 'assets' / 'fonts'
FONT_FILES = ('NotoSansJP-Regular.otf', 'NotoSansJP-Bold.otf')


def prepare_font_environment():
    # Offscreen Qt on Windows otherwise scans Qt's empty lib/fonts directory.
    # The explicit application registration below also works with fontconfig
    # disabled and does not depend on any OS fonts.
    if os.environ.get('QT_QPA_PLATFORM', '').split(':', 1)[0] == 'offscreen':
        os.environ.setdefault('QT_QPA_FONTDIR', str(FONT_DIRECTORY))


def verify_fonts(directory=FONT_DIRECTORY):
    manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        path = directory / name
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError('Bundled font or license is missing or damaged: ' + str(path))
    return manifest


def load_fonts(app):
    if app.property('psdock_font_loaded'):
        return FONT_FAMILY
    from PySide6.QtGui import QFont, QFontDatabase, QFontInfo
    verify_fonts()
    for filename in FONT_FILES:
        font_id = QFontDatabase.addApplicationFont(str(FONT_DIRECTORY / filename))
        if font_id < 0 or FONT_FAMILY not in QFontDatabase.applicationFontFamilies(font_id):
            raise RuntimeError('Cannot load the bundled Noto Sans JP font: ' + filename)
    font = QFont(FONT_FAMILY)
    font.setPixelSize(12)
    font.setWeight(QFont.Normal)
    app.setFont(font)
    if QFontInfo(app.font()).family() != FONT_FAMILY:
        raise RuntimeError('Qt did not select the bundled Noto Sans JP font.')
    app.setProperty('psdock_font_loaded', True)
    return FONT_FAMILY
