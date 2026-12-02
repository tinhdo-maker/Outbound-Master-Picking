import ctypes
import logging
import sys

from mpm import APP_NAME, paths


def main():
    logging.basicConfig(filename=str(paths.data_dir() / "app.log"), level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(message)s")
    sys.excepthook = lambda t, v, tb: logging.getLogger("mpm").error("Lỗi chưa bắt", exc_info=(t, v, tb))
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SPX.MasterPickMonitor")
    except Exception:
        pass
    from PySide6.QtWidgets import QApplication
    from mpm.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    win = MainWindow(mock="--mock" in sys.argv)
    win.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
