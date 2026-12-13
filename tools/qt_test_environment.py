"""The GUI suite loads the same private font files as the application."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from psdock.fonts import prepare_font_environment, load_fonts
prepare_font_environment()


def qt_test_application():
    from PySide6.QtGui import QFontInfo
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    load_fonts(app)
    if not getattr(app, '_psdock_test_fonts_checked', False):
        print(f'[Qt tests] platform={app.platformName()}; '
              f'bundled font={QFontInfo(app.font()).family()}', flush=True)
        app._psdock_test_fonts_checked = True
    return app
