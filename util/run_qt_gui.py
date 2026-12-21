import re
import sys
import queue
import argparse
import threading
import import_util

from pathlib import *
from gui_util import *

try:
  from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
  print('[ERROR] PySide6 is NOT installed: run "make install_gui" at RVX_RELEASE_HOME (or use "make bgui")')
  sys.exit(1)

from os_util import run_shell_cmd_with_terminal

LOG_COLOR_LIST = (
  (re.compile(r'\[ERROR\]|\berror\b|\*\*\*', re.IGNORECASE), '#d32f2f'),
  (re.compile(r'\[WARNING\]|\bwarning\b', re.IGNORECASE), '#ef6c00'),
  (re.compile(r'^\[(DIR|CMD|START|END|STOP)\]'), '#1565c0'),
)

class CommandWidget(QtWidgets.QFrame):
  def __init__(self, command:str, para_list:list, run_func):
    super().__init__()
    self.command = command
    self.para_edit_dict = {}
    self.setFrameShape(QtWidgets.QFrame.StyledPanel if para_list else QtWidgets.QFrame.NoFrame)
    layout = QtWidgets.QVBoxLayout(self)
    layout.setContentsMargins(2, 2, 2, 2)
    layout.setSpacing(2)
    self.button = QtWidgets.QPushButton(command)
    self.button.setMinimumHeight(32)
    self.button.clicked.connect(lambda: run_func(command, self.get_make_arg_list()))
    layout.addWidget(self.button)
    for para in para_list:
      edit = QtWidgets.QLineEdit()
      edit.setPlaceholderText(para)
      edit.setToolTip(para)
      edit.returnPressed.connect(self.button.click)
      layout.addWidget(edit)
      self.para_edit_dict[para] = edit

  def get_make_arg_list(self):
    return [f'{para}={edit.text().strip()}' for para, edit in self.para_edit_dict.items() if edit.text().strip()]

class RvxGui(QtWidgets.QMainWindow):
  COLUMN_SIZE = 6

  def __init__(self, path:Path, is_adv:bool, font_size):
    super().__init__()
    self.is_adv = is_adv
    self.font_size = font_size
    self.process = None
    self.path = None
    self.output_queue = queue.Queue()
    self.command_widget_list = []
    self.app_button_list = []
    self.build_ui()
    self.resize(1200, 800)
    self.open(path)
    self.timer = QtCore.QTimer(self)
    self.timer.timeout.connect(self.poll_output)
    self.timer.start(100)

  def build_ui(self):
    toolbar = self.addToolBar('main')
    toolbar.setMovable(False)
    style = self.style()
    self.parent_action = toolbar.addAction(style.standardIcon(QtWidgets.QStyle.SP_FileDialogToParent), 'Parent', self.move_parent)
    toolbar.addAction(style.standardIcon(QtWidgets.QStyle.SP_BrowserReload), 'Refresh', self.refresh)
    self.adv_check = QtWidgets.QCheckBox('Advanced')
    self.adv_check.setChecked(self.is_adv)
    self.adv_check.toggled.connect(self.set_adv)
    toolbar.addWidget(self.adv_check)
    toolbar.addSeparator()
    self.path_label = QtWidgets.QLabel()
    self.path_label.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
    toolbar.addWidget(self.path_label)

    self.nav_list = QtWidgets.QListWidget()
    self.nav_list.itemActivated.connect(lambda item: self.go_to(Path(item.data(QtCore.Qt.UserRole))))
    nav_dock = QtWidgets.QDockWidget('Directories', self)
    nav_dock.setFeatures(QtWidgets.QDockWidget.NoDockWidgetFeatures)
    nav_dock.setWidget(self.nav_list)
    self.addDockWidget(QtCore.Qt.LeftDockWidgetArea, nav_dock)
    self.resizeDocks([nav_dock], [200], QtCore.Qt.Horizontal)

    self.command_box = QtWidgets.QGroupBox('Commands')
    self.command_layout = QtWidgets.QGridLayout(self.command_box)

    self.log_edit = QtWidgets.QPlainTextEdit()
    self.log_edit.setReadOnly(True)
    self.log_edit.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
    self.log_edit.setMaximumBlockCount(100000)
    self.log_edit.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))

    log_bar = QtWidgets.QHBoxLayout()
    self.status_label = QtWidgets.QLabel('Idle')
    self.find_edit = QtWidgets.QLineEdit()
    self.find_edit.setPlaceholderText('Find in log')
    self.find_edit.setMaximumWidth(240)
    self.find_edit.returnPressed.connect(self.find_in_log)
    self.stop_button = QtWidgets.QPushButton('Stop')
    self.stop_button.clicked.connect(self.stop)
    clear_button = QtWidgets.QPushButton('Clear')
    clear_button.clicked.connect(self.log_edit.clear)
    log_bar.addWidget(self.status_label, 1)
    log_bar.addWidget(self.find_edit)
    log_bar.addWidget(self.stop_button)
    log_bar.addWidget(clear_button)

    log_widget = QtWidgets.QWidget()
    log_layout = QtWidgets.QVBoxLayout(log_widget)
    log_layout.setContentsMargins(0, 0, 0, 0)
    log_layout.addLayout(log_bar)
    log_layout.addWidget(self.log_edit)

    self.app_table = QtWidgets.QTableWidget()
    self.app_table.setEditTriggers(QtWidgets.QAbstractItemView.NoEditTriggers)
    self.app_table.setSelectionMode(QtWidgets.QAbstractItemView.NoSelection)
    self.app_table.setFocusPolicy(QtCore.Qt.NoFocus)
    self.app_box = QtWidgets.QGroupBox('Apps')
    app_layout = QtWidgets.QVBoxLayout(self.app_box)
    app_layout.addWidget(self.app_table)

    top_widget = QtWidgets.QWidget()
    top_layout = QtWidgets.QVBoxLayout(top_widget)
    top_layout.setContentsMargins(0, 0, 0, 0)
    top_layout.addWidget(self.command_box)
    top_layout.addWidget(self.app_box, 1)

    self.splitter = QtWidgets.QSplitter(QtCore.Qt.Vertical)
    self.splitter.addWidget(top_widget)
    self.splitter.addWidget(log_widget)
    self.splitter.setStretchFactor(1, 1)
    self.setCentralWidget(self.splitter)

  def append_log(self, text:str):
    scrollbar = self.log_edit.verticalScrollBar()
    at_end = scrollbar.value() >= scrollbar.maximum() - 2
    cursor = QtGui.QTextCursor(self.log_edit.document())
    cursor.movePosition(QtGui.QTextCursor.End)
    for line in text.splitlines(keepends=True):
      fmt = QtGui.QTextCharFormat()
      for pattern, color in LOG_COLOR_LIST:
        if pattern.search(line):
          fmt.setForeground(QtGui.QColor(color))
          break
      cursor.insertText(line, fmt)
    if at_end:
      scrollbar.setValue(scrollbar.maximum())

  def find_in_log(self):
    text = self.find_edit.text()
    if text and not self.log_edit.find(text):
      self.log_edit.moveCursor(QtGui.QTextCursor.Start)
      self.log_edit.find(text)

  def open(self, path:Path):
    QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
    try:
      info = get_gui_info(path)
      if info is None:
        self.append_log(f'[ERROR] no rvx gui at {path}\n')
        return
      self.path = path
      self.info = info
      size = get_font_size(info, self.font_size)
      if size:
        font = QtWidgets.QApplication.font()
        font.setPointSize(size)
        QtWidgets.QApplication.setFont(font)
      self.setWindowTitle(f'RVX GUI - {path.name}')
      self.path_label.setText(str(path))
      self.terminal_command_set = set(info.get('TERM_CMD', []))
      self.build_command()
      self.build_nav()
    finally:
      QtWidgets.QApplication.restoreOverrideCursor()

  def refresh(self):
    if self.path:
      self.open(self.path)

  def set_adv(self, is_adv:bool):
    self.is_adv = is_adv
    self.build_command()

  def build_command(self):
    while self.command_layout.count():
      self.command_layout.takeAt(0).widget().deleteLater()
    self.command_widget_list = []
    cmd_para_dict = get_cmd_para_dict(self.info)
    command_list = list(self.info['CMD_ALL'] if self.is_adv else self.info['CMD'])
    if self.is_adv:
      command_list += ['update_makefile', 'update_makefiles']
    for i, command in enumerate(command_list):
      widget = CommandWidget(command, cmd_para_dict[command], self.run)
      self.command_layout.addWidget(widget, i // self.COLUMN_SIZE, i % self.COLUMN_SIZE, QtCore.Qt.AlignTop)
      self.command_widget_list.append(widget)
    self.build_app()

  def build_app(self):
    app_list = get_app_list(self.info)
    cmd_list = get_app_cmd_list(self.info, self.is_adv)
    self.app_button_list = []
    table = self.app_table
    table.clear()
    table.setRowCount(len(app_list))
    table.setColumnCount(len(cmd_list))
    table.setVerticalHeaderLabels(app_list)
    table.setHorizontalHeaderLabels(cmd_list)
    for i, app in enumerate(app_list):
      for j, cmd in enumerate(cmd_list):
        button = QtWidgets.QToolButton()
        button.setText(cmd)
        button.setToolTip(f'{app}.{cmd}')
        button.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Expanding)
        button.clicked.connect(lambda checked=False, app=app, cmd=cmd: self.run(f'{app}.{cmd}', [], get_app_cmd_path(self.path, cmd), cmd))
        table.setCellWidget(i, j, button)
        self.app_button_list.append(button)
    table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
    self.app_box.setVisible(bool(app_list and cmd_list))
    self.update_button_state()
    QtCore.QTimer.singleShot(0, self.fit_splitter)

  def fit_splitter(self):
    top_height = self.command_box.sizeHint().height()
    if self.app_box.isVisibleTo(self):
      top_height += 60 + self.app_table.horizontalHeader().height() + self.app_table.verticalHeader().length()
    total_height = sum(self.splitter.sizes())
    top_height = min(top_height, total_height * 2 // 3)
    self.splitter.setSizes([top_height, total_height - top_height])

  def build_nav(self):
    self.nav_list.clear()
    parent_path, subpath_list = get_move_list(self.path)
    self.parent_path = parent_path
    self.parent_action.setEnabled(parent_path is not None)
    style = self.style()
    if parent_path:
      item = QtWidgets.QListWidgetItem(style.standardIcon(QtWidgets.QStyle.SP_FileDialogToParent), '..')
      item.setData(QtCore.Qt.UserRole, str(parent_path))
      self.nav_list.addItem(item)
    for subpath in subpath_list:
      item = QtWidgets.QListWidgetItem(style.standardIcon(QtWidgets.QStyle.SP_DirIcon), subpath.name)
      item.setData(QtCore.Qt.UserRole, str(subpath))
      self.nav_list.addItem(item)

  def go_to(self, path:Path):
    if self.process:
      self.statusBar().showMessage('wait until the running command ends', 3000)
      return
    self.open(path)

  def move_parent(self):
    if self.parent_path:
      self.go_to(self.parent_path)

  def update_button_state(self):
    is_running = self.process is not None
    for widget in self.command_widget_list:
      widget.button.setEnabled(not is_running)
    for button in self.app_button_list:
      button.setEnabled(not is_running)
    self.stop_button.setEnabled(is_running)

  def run(self, target:str, make_arg_list:list, cwd:Path = None, term_key:str = None):
    if self.process:
      return
    cwd = cwd or self.path
    cmd = get_make_cmd(target, make_arg_list)
    if (term_key or target) in self.terminal_command_set:
      self.append_log(f'\n[DIR] {cwd}\n[CMD] {" ".join(cmd[2:])} (in terminal)\n')
      try:
        run_shell_cmd_with_terminal(cmd=' '.join(cmd), cwd=cwd)
      except AssertionError as e:
        self.append_log(f'[ERROR] {e}\n')
      return
    self.append_log(f'\n[DIR] {cwd}\n[CMD] {" ".join(cmd[2:])}\n[START] {target}\n')
    self.log_edit.verticalScrollBar().setValue(self.log_edit.verticalScrollBar().maximum())
    self.process = start_process(cmd, cwd)
    self.running_target = target
    self.status_label.setText(f'Running: {target}')
    self.update_button_state()
    threading.Thread(target=self.read_output, args=(self.process,), daemon=True).start()

  def read_output(self, process):
    for line in process.stdout:
      self.output_queue.put(line)
    process.wait()
    self.output_queue.put(process)

  def poll_output(self):
    text_list = []
    try:
      while True:
        item = self.output_queue.get_nowait()
        if isinstance(item, str):
          text_list.append(ANSI_ESCAPE.sub('', item))
        else:
          if text_list:
            self.append_log(''.join(text_list))
            text_list = []
          self.finish(item)
    except queue.Empty:
      pass
    if text_list:
      self.append_log(''.join(text_list))

  def finish(self, process):
    rc = process.returncode
    self.append_log(f'[END] {self.running_target} (rc={rc})\n')
    self.status_label.setText(f'Done: {self.running_target} (rc={rc})')
    self.process = None
    self.update_button_state()
    self.build_nav()

  def stop(self):
    if self.process:
      self.append_log('[STOP]\n')
      stop_process(self.process)

  def closeEvent(self, event):
    self.stop()
    event.accept()

if __name__ == '__main__':
  parser = argparse.ArgumentParser(description='RVX GUI')
  parser.add_argument('-path', '-p', help='Makefile path')
  parser.add_argument('-font', '-f', help='Font')
  parser.add_argument('--adv', action="store_true", help='if advanced')
  parser.add_argument('--detach', action="store_true", help='run in background')
  args = parser.parse_args()

  assert args.path
  makefile_path = Path(args.path).resolve().absolute()
  assert makefile_path.is_dir(), makefile_path

  if args.detach:
    if not detach_self(__file__, makefile_path, args.font, args.adv, waits_ready=True):
      print('[ERROR] RVX GUI failed to start: run "make check_gui" at RVX_RELEASE_HOME (or use "make bgui")')
      sys.exit(1)
  else:
    app = QtWidgets.QApplication(sys.argv)
    window = RvxGui(makefile_path, args.adv, args.font)
    window.show()
    QtCore.QTimer.singleShot(0, notify_ready)
    sys.exit(app.exec())
