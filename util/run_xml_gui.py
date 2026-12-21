import sys
import argparse

from pathlib import Path
from gui_util import detach, notify_ready
from platform_xml_model import *

try:
  from PySide6 import QtCore, QtGui, QtWidgets
except ImportError:
  print('[ERROR] PySide6 is NOT installed: run "make install_gui" at RVX_RELEASE_HOME')
  sys.exit(1)

FILE_FILTER = 'RVX platform (*.xml)'
SCHEMA = get_schema()

def make_button_bar(*button_list):
  layout = QtWidgets.QHBoxLayout()
  layout.setContentsMargins(0, 0, 0, 0)
  for button in button_list:
    layout.addWidget(button)
  layout.addStretch(1)
  return layout

def make_button(text:str, func):
  button = QtWidgets.QPushButton(text)
  button.clicked.connect(func)
  return button

def set_combo_list(combo:QtWidgets.QComboBox, item_list:tuple):
  text = combo.currentText()
  combo.clear()
  combo.addItems(item_list)
  if text and combo.findText(text) < 0:
    combo.addItem(text)
  combo.setCurrentText(text)

class SpecRow:
  def __init__(self, field:SpecField, form:QtWidgets.QFormLayout):
    self.field = field
    self.form = form
    self.check = QtWidgets.QCheckBox(field.name)
    self.check.setToolTip(field.help)
    self.check.setMinimumWidth(240)
    if field.kind == 'bool':
      self.editor = QtWidgets.QComboBox()
      self.editor.setEditable(True)
      self.editor.addItems(('True', 'False'))
    else:
      self.editor = QtWidgets.QLineEdit()
      self.editor.setPlaceholderText(field.default)
    self.editor.setToolTip(f'{field.help} (default: {field.default})')
    self.editor.setMinimumWidth(120)
    help_label = QtWidgets.QLabel(f'{field.help}  [default: {field.default}]' if field.default else field.help)
    help_label.setStyleSheet('color: gray;')
    row = QtWidgets.QHBoxLayout()
    row.addWidget(self.editor)
    row.addWidget(help_label, 1)
    form.addRow(self.check, row)
    self.row_widget_list = (self.check, self.editor, help_label)
    self.check.toggled.connect(self.editor.setEnabled)
    self.type = None
    self.set(None)

  def set(self, define):
    self.type = define.type if define else SCHEMA.kind_type_attr.get(self.field.kind)
    self.check.setChecked(define is not None)
    self.editor.setEnabled(define is not None)
    if self.field.kind == 'bool':
      self.editor.setCurrentText(define.value if define else 'True')
    else:
      self.editor.setText(define.value if define else '')

  def set_visible(self, is_visible:bool):
    if hasattr(self.form, 'setRowVisible'):
      self.form.setRowVisible(self.check, is_visible)
    else:
      for widget in self.row_widget_list:
        widget.setVisible(is_visible)

  def get(self):
    if not self.check.isChecked():
      return None
    if self.field.kind == 'bool':
      value = self.editor.currentText().strip()
    else:
      value = self.editor.text().strip()
    return Define(self.field.name, value, self.type)

class Table(QtWidgets.QWidget):
  def __init__(self, header_list:list, combo_dict:dict = None, name_list:tuple = (), name_type_dict:dict = None, editable_set:set = frozenset()):
    super().__init__()
    self.combo_dict = combo_dict or {}
    self.editable_set = editable_set
    self.name_type_dict = name_type_dict or {}
    self.table = QtWidgets.QTableWidget(0, len(header_list))
    self.table.setHorizontalHeaderLabels(header_list)
    self.table.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.Stretch)
    self.table.verticalHeader().setVisible(False)
    self.add_button = QtWidgets.QToolButton()
    self.add_button.setText('Add')
    self.add_button.clicked.connect(lambda: self.add_row())
    self.set_name_list(name_list)
    layout = QtWidgets.QVBoxLayout(self)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addLayout(make_button_bar(self.add_button, make_button('Remove', self.remove_row), make_button('Up', lambda: self.move_row(-1)), make_button('Down', lambda: self.move_row(1))))
    layout.addWidget(self.table)

  def set_name_list(self, name_list:tuple):
    if not name_list:
      self.add_button.setMenu(None)
      self.add_button.setPopupMode(QtWidgets.QToolButton.DelayedPopup)
      return
    menu = QtWidgets.QMenu(self.add_button)
    for name in name_list:
      menu.addAction(name, lambda name=name: self.add_row([name, self.name_type_dict.get(name, '')]))
    self.add_button.setMenu(menu)
    self.add_button.setPopupMode(QtWidgets.QToolButton.MenuButtonPopup)

  def set_combo_list(self, column:int, item_list:tuple):
    self.combo_dict[column] = item_list
    for row in range(self.table.rowCount()):
      set_combo_list(self.table.cellWidget(row, column), item_list)

  def add_row(self, value_list:list = None):
    value_list = list(value_list or [])
    row = self.table.rowCount()
    self.table.insertRow(row)
    for column in range(self.table.columnCount()):
      value = value_list[column] if column < len(value_list) else ''
      if column in self.combo_dict:
        combo = QtWidgets.QComboBox()
        combo.setEditable(column in self.editable_set)
        combo.addItems(self.combo_dict[column])
        if value and combo.findText(value) < 0:
          combo.addItem(value)
        combo.setCurrentText(value or '')
        self.table.setCellWidget(row, column, combo)
      else:
        self.table.setItem(row, column, QtWidgets.QTableWidgetItem(value or ''))
    self.table.setCurrentCell(row, 0)

  def remove_row(self):
    row = self.table.currentRow()
    if row >= 0:
      self.table.removeRow(row)

  def move_row(self, offset:int):
    row = self.table.currentRow()
    target = row + offset
    if row < 0 or not (0 <= target < self.table.rowCount()):
      return
    value_list_list = self.get_rows()
    value_list_list[row], value_list_list[target] = value_list_list[target], value_list_list[row]
    self.set_rows(value_list_list)
    self.table.setCurrentCell(target, 0)

  def set_rows(self, value_list_list:list):
    self.table.setRowCount(0)
    for value_list in value_list_list:
      self.add_row(value_list)

  def get_rows(self):
    value_list_list = []
    for row in range(self.table.rowCount()):
      value_list = []
      for column in range(self.table.columnCount()):
        widget = self.table.cellWidget(row, column)
        if widget:
          value_list.append(widget.currentText().strip())
        else:
          item = self.table.item(row, column)
          value_list.append(item.text().strip() if item else '')
      value_list_list.append(value_list)
    return value_list_list

class IpEditor(QtWidgets.QWidget):
  def __init__(self):
    super().__init__()
    self.ip_list = []
    self.current = None
    self.list_widget = QtWidgets.QListWidget()
    self.list_widget.currentRowChanged.connect(self.select)
    left = QtWidgets.QVBoxLayout()
    left.addLayout(make_button_bar(make_button('Add', self.add), make_button('Remove', self.remove), make_button('Up', lambda: self.move(-1)), make_button('Down', lambda: self.move(1))))
    left.addWidget(self.list_widget)
    left_widget = QtWidgets.QWidget()
    left_widget.setLayout(left)

    self.name_edit = QtWidgets.QLineEdit()
    self.name_edit.textChanged.connect(self.rename)
    self.library_combo = QtWidgets.QComboBox()
    self.library_combo.setEditable(True)
    self.domain_edit = QtWidgets.QLineEdit()
    self.domain_edit.setPlaceholderText('(none)')
    self.parameter_table = Table(['id', 'value'])
    self.form_widget = QtWidgets.QWidget()
    form = QtWidgets.QFormLayout(self.form_widget)
    form.addRow('name', self.name_edit)
    form.addRow('library_name', self.library_combo)
    form.addRow('domain', self.domain_edit)
    form.addRow('parameter', self.parameter_table)

    splitter = QtWidgets.QSplitter()
    splitter.addWidget(left_widget)
    splitter.addWidget(self.form_widget)
    splitter.setStretchFactor(1, 1)
    layout = QtWidgets.QVBoxLayout(self)
    layout.addWidget(QtWidgets.QLabel(f'IP instances other than {SCHEMA.main_core_name} (the main core is set in the Platform tab)'))
    layout.addWidget(splitter, 1)

  def set(self, ip_list:list):
    self.current = None
    self.ip_list = ip_list
    self.list_widget.clear()
    for ip in ip_list:
      self.list_widget.addItem(ip.name)
    self.form_widget.setEnabled(bool(ip_list))
    if ip_list:
      self.list_widget.setCurrentRow(0)

  def store(self):
    ip = self.current
    if ip is None:
      return
    ip.name = self.name_edit.text().strip()
    ip.library_name = self.library_combo.currentText().strip()
    domain = self.domain_edit.text().strip()
    ip.domain = domain if domain else None
    ip.parameter_list = [tuple(row) for row in self.parameter_table.get_rows()]

  def get(self):
    self.store()
    return self.ip_list

  def select(self, row:int):
    self.store()
    self.current = self.ip_list[row] if 0 <= row < len(self.ip_list) else None
    self.form_widget.setEnabled(self.current is not None)
    if self.current is None:
      return
    ip = self.current
    self.name_edit.setText(ip.name)
    self.library_combo.setCurrentText(ip.library_name)
    self.domain_edit.setText(ip.domain or '')
    self.parameter_table.set_rows([list(each) for each in ip.parameter_list])

  def rename(self, text:str):
    item = self.list_widget.currentItem()
    if item:
      item.setText(text)

  def add(self):
    self.store()
    name_set = {ip.name for ip in self.ip_list}
    index = 0
    while f'i_user{index}' in name_set:
      index += 1
    self.ip_list.append(IpInstance(f'i_user{index}', 'user_slaveif_apb_clkin'))
    self.current = None
    self.list_widget.addItem(self.ip_list[-1].name)
    self.list_widget.setCurrentRow(len(self.ip_list)-1)

  def remove(self):
    row = self.list_widget.currentRow()
    if row < 0:
      return
    self.current = None
    del self.ip_list[row]
    self.set(self.ip_list)
    if self.ip_list:
      self.list_widget.setCurrentRow(min(row, len(self.ip_list)-1))

  def move(self, offset:int):
    row = self.list_widget.currentRow()
    target = row + offset
    if row < 0 or not (0 <= target < len(self.ip_list)):
      return
    self.store()
    self.ip_list[row], self.ip_list[target] = self.ip_list[target], self.ip_list[row]
    self.set(self.ip_list)
    self.list_widget.setCurrentRow(target)

class XmlGui(QtWidgets.QMainWindow):
  def __init__(self, path:Path, default_name:str = None, is_adv:bool = False):
    super().__init__()
    self.path = None
    self.saved_text = None
    self.model = None
    self.is_adv = is_adv
    self.build_ui()
    self.apply_adv()
    self.resize(1100, 800)
    if path and path.is_file():
      self.open_path(path)
    else:
      self.load(PlatformModel.new(default_name or (path.stem if path else 'new_platform'), SCHEMA), path)

  def build_ui(self):
    toolbar = self.addToolBar('main')
    toolbar.setMovable(False)
    for text, key, func in (('New', QtGui.QKeySequence.New, self.new_file), ('Open', QtGui.QKeySequence.Open, self.open_file),
                            ('Save', QtGui.QKeySequence.Save, self.save), ('Save As', QtGui.QKeySequence.SaveAs, self.save_as),
                            ('Check', None, self.check)):
      action = toolbar.addAction(text, func)
      if key is not None:
        action.setShortcut(key)
    toolbar.addSeparator()
    adv_action = toolbar.addAction('Advanced')
    adv_action.setCheckable(True)
    adv_action.setChecked(self.is_adv)
    adv_action.setToolTip('show experimental items')
    adv_action.toggled.connect(self.set_adv)
    self.path_label = QtWidgets.QLabel()
    self.statusBar().addPermanentWidget(self.path_label, 1)

    self.tab = QtWidgets.QTabWidget()
    self.setCentralWidget(self.tab)

    platform_widget = QtWidgets.QWidget()
    form = QtWidgets.QFormLayout(platform_widget)
    self.name_edit = QtWidgets.QLineEdit()
    self.status_edit = QtWidgets.QLineEdit()
    self.core_combo = QtWidgets.QComboBox()
    self.core_combo.setEditable(True)
    form.addRow('name', self.name_edit)
    form.addRow('status', self.status_edit)
    form.addRow(f'main core ({SCHEMA.main_core_name})', self.core_combo)
    form.addRow(QtWidgets.QLabel('Spec defines, IP instances, clocks and SW/Sim defines are in the next tabs; Check validates the platform.'))
    self.tab.addTab(platform_widget, 'Platform')

    spec_widget = QtWidgets.QWidget()
    spec_layout = QtWidgets.QVBoxLayout(spec_widget)
    self.spec_row_list = []
    self.spec_box_dict = {}
    group_dict = {}
    for field in SCHEMA.spec_field_list:
      if field.group not in group_dict:
        box = QtWidgets.QGroupBox(field.group)
        group_dict[field.group] = QtWidgets.QFormLayout(box)
        spec_layout.addWidget(box)
        self.spec_box_dict[field.group] = box
      self.spec_row_list.append(SpecRow(field, group_dict[field.group]))
    other_box = QtWidgets.QGroupBox('Other spec defines')
    other_layout = QtWidgets.QVBoxLayout(other_box)
    self.spec_other_table = Table(['name', 'type', 'value'], {1: SCHEMA.value_type_list})
    self.spec_other_table.setMinimumHeight(160)
    other_layout.addWidget(self.spec_other_table)
    spec_layout.addWidget(other_box)
    scroll = QtWidgets.QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(spec_widget)
    self.tab.addTab(scroll, 'Spec')

    self.ip_editor = IpEditor()
    self.tab.addTab(self.ip_editor, 'IP Instances')

    self.clock_table = Table(['name', 'type', 'value (Hz, or a clock name for equal)'], {0: (), 1: SCHEMA.clock_type_list}, editable_set={0})
    self.tab.addTab(self.clock_table, 'Clocks')

    self.sw_table = Table(['name', 'type', 'value'], {1: SCHEMA.value_type_list}, name_type_dict=SCHEMA.sw_define_dict)
    self.tab.addTab(self.sw_table, 'SW Define')
    self.sim_table = Table(['name', 'type', 'value'], {1: SCHEMA.value_type_list}, name_type_dict=SCHEMA.sim_define_dict)
    self.tab.addTab(self.sim_table, 'Sim Define')

    self.other_edit = QtWidgets.QPlainTextEdit()
    self.other_edit.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
    self.other_edit.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
    other_widget = QtWidgets.QWidget()
    other_layout = QtWidgets.QVBoxLayout(other_widget)
    other_layout.addWidget(QtWidgets.QLabel('Other elements of <platform> (signal, gpio, user_info, pact, ...), as raw XML'))
    other_layout.addWidget(self.other_edit)
    self.tab.addTab(other_widget, 'Other XML')

    self.preview_edit = QtWidgets.QPlainTextEdit()
    self.preview_edit.setReadOnly(True)
    self.preview_edit.setFont(QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont))
    self.preview_edit.setLineWrapMode(QtWidgets.QPlainTextEdit.NoWrap)
    self.preview_index = self.tab.addTab(self.preview_edit, 'XML Preview')
    self.tab.currentChanged.connect(self.update_preview)

  def set_adv(self, is_adv:bool):
    self.is_adv = is_adv
    self.apply_adv()

  def apply_adv(self):
    get_name_list = lambda name_list: SCHEMA.get_name_list(name_list, self.is_adv)
    set_combo_list(self.core_combo, get_name_list(SCHEMA.core_library_list))
    set_combo_list(self.ip_editor.library_combo, get_name_list(SCHEMA.ip_library_list))
    self.clock_table.set_combo_list(0, get_name_list(SCHEMA.clock_name_list))
    self.sw_table.set_name_list(get_name_list(SCHEMA.sw_define_dict))
    self.sim_table.set_name_list(get_name_list(SCHEMA.sim_define_dict))
    self.update_spec_visible()

  def update_spec_visible(self):
    group_visible_dict = {}
    for row in self.spec_row_list:
      is_visible = self.is_adv or row.check.isChecked() or row.field.name not in SCHEMA.experimental_set
      row.set_visible(is_visible)
      group_visible_dict[row.field.group] = group_visible_dict.get(row.field.group, False) or is_visible
    for group, box in self.spec_box_dict.items():
      box.setVisible(group_visible_dict[group])

  def load(self, model:PlatformModel, path:Path, saved_text:str = None):
    self.model = model
    self.path = path
    self.name_edit.setText(model.name)
    self.status_edit.setText(model.status)
    main_core = next((ip for ip in model.ip_list if ip.name == SCHEMA.main_core_name), None)
    self.core_combo.setCurrentText(main_core.library_name if main_core else '')
    spec_dict = {define.name: define for define in model.spec_list}
    for row in self.spec_row_list:
      row.set(spec_dict.get(row.field.name))
    self.update_spec_visible()
    self.spec_other_table.set_rows([[d.name, d.type or '', d.value] for d in model.spec_list if d.name not in SCHEMA.spec_field_dict])
    self.ip_editor.set([IpInstance(ip.name, ip.library_name, ip.domain, list(ip.parameter_list)) for ip in model.ip_list if ip.name != SCHEMA.main_core_name])
    self.clock_table.set_rows([[d.name, d.type or '', d.value] for d in model.clock_list])
    self.sw_table.set_rows([[d.name, d.type or '', d.value] for d in model.sw_list])
    self.sim_table.set_rows([[d.name, d.type or '', d.value] for d in model.sim_list])
    self.other_edit.setPlainText(other_to_text(model.other_list, model.indent))
    self.saved_text = saved_text
    self.update_title()
    if self.tab.currentIndex() == self.preview_index:
      self.update_preview()

  def gather(self):
    model = self.model
    model.name = self.name_edit.text().strip()
    model.status = self.status_edit.text().strip()
    spec_dict = {}
    for row in self.spec_row_list:
      define = row.get()
      if define:
        spec_dict[define.name] = define
    for name, type, value in self.spec_other_table.get_rows():
      if name:
        spec_dict.setdefault(name, Define(name, value, type))
    old_order = [define.name for define in model.spec_list]
    model.spec_list = sorted(spec_dict.values(), key=lambda d: (old_order.index(d.name) if d.name in old_order else len(old_order) + list(spec_dict).index(d.name)))
    index = next((i for i, ip in enumerate(model.ip_list) if ip.name == SCHEMA.main_core_name), 0)
    main_core = model.ip_list[index] if index < len(model.ip_list) and model.ip_list[index].name == SCHEMA.main_core_name else IpInstance(SCHEMA.main_core_name)
    main_core.library_name = self.core_combo.currentText().strip()
    ip_list = list(self.ip_editor.get())
    ip_list.insert(min(index, len(ip_list)), main_core)
    model.ip_list = ip_list
    model.clock_list = [Define(row[0], row[2], row[1]) for row in self.clock_table.get_rows() if any(row)]
    model.sw_list = [Define(row[0], row[2], row[1]) for row in self.sw_table.get_rows() if any(row)]
    model.sim_list = [Define(row[0], row[2], row[1]) for row in self.sim_table.get_rows() if any(row)]
    model.other_list = text_to_other(self.other_edit.toPlainText())
    return model

  def get_text(self):
    try:
      return self.gather().to_text()
    except Exception as error:
      QtWidgets.QMessageBox.critical(self, 'Invalid input', str(error))
      return None

  def update_preview(self, index:int = None):
    if self.tab.currentIndex() != self.preview_index:
      return
    try:
      self.preview_edit.setPlainText(self.gather().to_text())
    except Exception as error:
      self.preview_edit.setPlainText(f'[ERROR] {error}')

  def update_title(self):
    name = self.path.name if self.path else 'untitled'
    self.setWindowTitle(f'{name} - RVX Platform XML')
    self.path_label.setText(str(self.path) + ('' if self.path and self.path.exists() else ' (new)') if self.path else '(not saved)')

  def is_modified(self):
    try:
      return self.gather().to_text() != self.saved_text
    except Exception:
      return True

  def confirm_discard(self):
    if not self.is_modified():
      return True
    answer = QtWidgets.QMessageBox.question(self, 'Discard changes', 'The platform has unsaved changes. Discard them?')
    return answer == QtWidgets.QMessageBox.Yes

  def new_file(self):
    if self.confirm_discard():
      self.load(PlatformModel.new('new_platform', SCHEMA), None)

  def open_file(self):
    if not self.confirm_discard():
      return
    start = str(self.path.parent if self.path else Path.cwd())
    name, _ = QtWidgets.QFileDialog.getOpenFileName(self, 'Open', start, FILE_FILTER)
    if name:
      self.open_path(Path(name))

  def open_path(self, path:Path):
    try:
      text = path.read_text(encoding='utf8')
      model = PlatformModel.from_text(text)
    except Exception as error:
      QtWidgets.QMessageBox.critical(self, 'Open failed', f'{path}\n{error}')
      return
    self.load(model, path, model.to_text())
    if model.lost_comment_list:
      where = ', '.join(sorted(set(model.lost_comment_list)))
      QtWidgets.QMessageBox.warning(self, 'Comments', f'{path.name} has comments inside <{where}>; saving removes them.')

  def check(self):
    try:
      model = self.gather()
    except Exception as error:
      QtWidgets.QMessageBox.critical(self, 'Check', str(error))
      return
    error_list, warning_list = model.validate(self.path, SCHEMA)
    if not error_list and not warning_list:
      QtWidgets.QMessageBox.information(self, 'Check', 'No problem found')
      return
    message = '\n'.join([f'[ERROR] {each}' for each in error_list] + [f'[WARNING] {each}' for each in warning_list])
    (QtWidgets.QMessageBox.critical if error_list else QtWidgets.QMessageBox.warning)(self, 'Check', message)

  def save(self):
    if self.path is None:
      return self.save_as()
    return self.write(self.path)

  def save_as(self):
    start = self.path or Path.cwd() / f'{self.name_edit.text().strip() or "new_platform"}.xml'
    name, _ = QtWidgets.QFileDialog.getSaveFileName(self, 'Save As', str(start), FILE_FILTER)
    if not name:
      return False
    path = Path(name)
    if path.suffix != '.xml':
      path = path.with_suffix('.xml')
    return self.write(path)

  def write(self, path:Path):
    text = self.get_text()
    if text is None:
      return False
    error_list, _ = self.model.validate(path, SCHEMA)
    if error_list:
      answer = QtWidgets.QMessageBox.question(self, 'Save', '\n'.join(f'[ERROR] {each}' for each in error_list) + '\n\nSave anyway?')
      if answer != QtWidgets.QMessageBox.Yes:
        return False
    try:
      path.write_text(text, encoding='utf8')
    except OSError as error:
      QtWidgets.QMessageBox.critical(self, 'Save failed', str(error))
      return False
    self.path = path
    self.saved_text = text
    self.update_title()
    self.statusBar().showMessage(f'saved {path}', 5000)
    return True

  def closeEvent(self, event):
    event.accept() if self.confirm_discard() else event.ignore()

if __name__ == '__main__':
  parser = argparse.ArgumentParser(description='RVX platform XML editor')
  parser.add_argument('file', nargs='?', help='platform xml file')
  parser.add_argument('-name', '-n', help='platform name for a new file')
  parser.add_argument('-schema', '-s', help=f'schema file of the selectable items (default: {SCHEMA_FILE.name})')
  parser.add_argument('--adv', action='store_true', help='show experimental items')
  parser.add_argument('--detach', action='store_true', help='run in background')
  args = parser.parse_args()
  path = Path(args.file).resolve() if args.file else None

  if args.detach:
    cmd = [sys.executable, __file__] + ([str(path)] if path else []) + (['-name', args.name] if args.name else []) + (['-schema', str(Path(args.schema).resolve())] if args.schema else []) + (['--adv'] if args.adv else [])
    if not detach(cmd, waits_ready=True):
      print('[ERROR] RVX platform XML editor failed to start: run "make check_gui" at RVX_RELEASE_HOME')
      sys.exit(1)
  else:
    if args.schema:
      SCHEMA = get_schema(args.schema)
    app = QtWidgets.QApplication(sys.argv[:1])
    window = XmlGui(path, args.name, args.adv)
    window.show()
    QtCore.QTimer.singleShot(0, notify_ready)
    sys.exit(app.exec())
