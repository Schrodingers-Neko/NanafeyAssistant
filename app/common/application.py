from PySide6.QtWidgets import QApplication

from app.common import collector


def create_application(argv):
    app = QApplication(argv)
    # 对话框关闭后保留托盘任务，退出由主窗口显式调用 quit。
    app.setQuitOnLastWindowClosed(False)
    # 只在界面线程回收循环引用，后台线程回收会在别的线程销毁 Qt 对象（见 collector.py）。
    collector.install(app)
    return app
