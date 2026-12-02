"""PySide6 giả (chỉ để chạy thử luồng Python của code giao diện khi môi trường không có PySide6).
Không kiểm tra được hình dạng thật hay API Qt; chỉ bắt lỗi tên biến, thuộc tính, luồng dữ liệu."""
import sys
import types


class Signal:
    def __init__(self, *a):
        self.slots = []

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        key = "_sig_" + self.name
        if key not in obj.__dict__:
            obj.__dict__[key] = _BoundSignal()
        return obj.__dict__[key]


class _BoundSignal:
    def __init__(self):
        self.slots = []

    def connect(self, fn):
        self.slots.append(fn)

    def emit(self, *a):
        for s in list(self.slots):
            s(*a)


class Any:
    """Widget giả: chấp nhận mọi lời gọi; nhớ text/giá trị đơn giản để test đọc lại."""
    _count = 0

    def __init__(self, *a, **k):
        self.__dict__["_t"] = a[0] if a and isinstance(a[0], str) else ""
        self.__dict__["_children"] = []
        self.__dict__["_val"] = 0
        self.__dict__["_vis"] = True
        self.__dict__["_items"] = []

    _SIGNALS = {"clicked", "toggled", "textChanged", "currentRowChanged", "timeout", "stateChanged", "valueChanged",
                "currentIndexChanged", "editingFinished"}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name in Any._SIGNALS:
            key = "_sig_" + name
            if key not in self.__dict__:
                self.__dict__[key] = _BoundSignal()
            return self.__dict__[key]

        def f(*a, **k):
            if name == "setText" or name == "setPlainText":
                self.__dict__["_t"] = a[0]
            elif name in ("text", "toPlainText", "currentText"):
                return self.__dict__["_t"]
            elif name == "setValue":
                self.__dict__["_val"] = a[0]
            elif name == "value":
                return self.__dict__["_val"]
            elif name in ("isVisible",):
                return self.__dict__["_vis"]
            elif name == "setVisible":
                self.__dict__["_vis"] = a[0]
            elif name == "show":
                self.__dict__["_vis"] = True
            elif name == "hide":
                self.__dict__["_vis"] = False
            elif name in ("count", "rowCount", "currentRow", "currentIndex", "width", "height"):
                return len(self.__dict__["_items"]) if name in ("count", "rowCount") else 800 if name in ("width", "height") else 0
            elif name in ("addItem", "addWidget", "insertWidget", "addLayout", "addTab"):
                self.__dict__["_items"].append(a[-1] if a else None)
            elif name in ("isChecked", "isEnabled", "isValid"):
                return False if name == "isChecked" else True
            elif name == "takeAt":
                items = self.__dict__["_items"]
                return items.pop(0) if items else Any()
            elif name == "findText":
                return -1
            elif name in ("item", "itemAt", "viewport", "horizontalHeader", "styleHints", "palette",
                          "window", "color", "application", "instance", "parent", "currentData", "checkState"):
                return Any()
            elif name == "exec":
                return 1
            return Any()
        return f

    def __call__(self, *a, **k):
        return Any()

    def __or__(self, other):
        return self

    __ror__ = __or__


def _ns():
    return types.SimpleNamespace(**{n: Any() for n in ("PointingHandCursor", "AlignLeft", "AlignTop", "AlignRight", "Horizontal",
                                                      "Checked", "Unchecked", "UserRole", "ItemIsUserCheckable", "WindowModal", "Dark")})


class _Qt:
    CursorShape = _ns()
    AlignmentFlag = _ns()
    Orientation = _ns()
    CheckState = _ns()
    ItemDataRole = _ns()
    ItemFlag = _ns()
    WindowModality = _ns()
    ColorScheme = _ns()


def install():
    names = {
        "PySide6": {},
        "PySide6.QtCore": {"Qt": _Qt, "Signal": Signal, "QTimer": type("QTimer", (Any,), {"singleShot": staticmethod(lambda ms, fn: None)}), "QObject": Any},
        "PySide6.QtGui": {"QIcon": Any, "QColor": Any},
        "PySide6.QtWidgets": {n: Any for n in (
            "QApplication QCheckBox QDialog QFrame QGridLayout QHBoxLayout QLabel QPushButton QScrollArea QTableWidget "
            "QTableWidgetItem QVBoxLayout QWidget QComboBox QDoubleSpinBox QFileDialog QFormLayout QGroupBox QLineEdit "
            "QListWidget QListWidgetItem QMessageBox QSpinBox QColorDialog QPlainTextEdit QTextEdit QMainWindow "
            "QProgressDialog QSplitter QTabWidget").split()},
    }
    for n, attrs in names.items():
        m = types.ModuleType(n)
        m.__dict__.update(attrs)
        sys.modules[n] = m
    # các class cần mang hành vi widget thật tối thiểu
    W = sys.modules["PySide6.QtWidgets"]
    for n in ("QFrame", "QWidget", "QDialog", "QMainWindow"):
        setattr(W, n, type(n, (Any,), {}))
    W.QMessageBox.StandardButton = types.SimpleNamespace(Yes=1, No=2)
    W.QMessageBox = type("QMessageBox", (Any,), {"StandardButton": types.SimpleNamespace(Yes=1, No=2),
                                                 "question": staticmethod(lambda *a: 1), "warning": staticmethod(lambda *a: 0),
                                                 "information": staticmethod(lambda *a: 0)})
    W.QTableWidget = type("QTableWidget", (Any,), {"EditTrigger": types.SimpleNamespace(NoEditTriggers=0)})
    W.QApplication = type("QApplication", (Any,), {"instance": staticmethod(lambda: Any()), "quit": staticmethod(lambda: None), "primaryScreen": staticmethod(lambda: None)})
    W.QFormLayout = type("QFormLayout", (Any,), {"RowWrapPolicy": types.SimpleNamespace(WrapLongRows=0)})
    W.QDialog.exec = lambda self: 1
