import re
import json
import xml.etree.ElementTree as ET

from pathlib import Path
from typing import NamedTuple
from xml.sax.saxutils import escape, quoteattr

class SpecField(NamedTuple):
  name: str
  kind: str
  default: str
  group: str
  help: str

SCHEMA_FILE = Path(__file__).resolve().parent / 'platform_xml_schema.json'

class Schema:
  def __init__(self, path:Path = None):
    self.path = Path(path) if path else SCHEMA_FILE
    data = json.loads(self.path.read_text(encoding='utf8'))
    self.spec_field_list = tuple(SpecField(each['name'], each['kind'], each.get('default', ''), group['group'], each.get('help', ''))
                                 for group in data['spec_group'] for each in group['define'])
    self.spec_field_dict = {field.name: field for field in self.spec_field_list}
    self.kind_type_attr = data.get('kind_type_attr', {})
    self.forbidden_spec_set = frozenset(data.get('forbidden_spec', ()))
    self.exclusive_spec_list = tuple(tuple(each) for each in data.get('exclusive_spec', ()))
    self.main_core_name = data.get('main_core_name', 'i_main_core')
    self.core_library_list = tuple(data.get('core_library', ()))
    self.ip_library_list = tuple(data.get('ip_library', ()))
    self.builtin_clock_set = frozenset(data.get('builtin_clock', ()))
    self.clock_name_list = tuple(data.get('clock_name', ()))
    self.clock_type_list = tuple(data.get('clock_type', ('dec', 'equal', 'external')))
    self.value_type_list = tuple(data.get('value_type', ('', 'bool', 'dec', 'hex', 'byte')))
    self.sw_define_dict = dict(data.get('sw_define', {}))
    self.sim_define_dict = dict(data.get('sim_define', {}))
    self.experimental_set = frozenset(data.get('experimental', ()))
    new_platform = data.get('new_platform', {})
    self.new_main_core = new_platform.get('main_core', '')
    self.new_spec_list = tuple((each['name'], each['value']) for each in new_platform.get('spec', ()))
    assert len(self.spec_field_dict) == len(self.spec_field_list), f'{self.path}: a spec define is duplicated'

  def get_name_list(self, name_list, is_adv:bool):
    return tuple(name for name in name_list if is_adv or name not in self.experimental_set)

_schema_dict = {}

def get_schema(path:Path = None):
  key = str(Path(path).resolve()) if path else ''
  if key not in _schema_dict:
    _schema_dict[key] = Schema(path)
  return _schema_dict[key]

MANAGED_TAG_LIST = ('name', 'status', 'spec', 'ip_instance', 'clock_info', 'sw_define', 'sim_define')
OTHER = 'other'

class Define:
  def __init__(self, name='', value='', type=None):
    self.name = name
    self.value = value
    self.type = type or None

class IpInstance:
  def __init__(self, name='', library_name='', domain=None, parameter_list=None):
    self.name = name
    self.library_name = library_name
    self.domain = domain
    self.parameter_list = parameter_list or []

class PlatformModel:
  def __init__(self):
    self.name = ''
    self.status = 'described'
    self.spec_list = []
    self.ip_list = []
    self.clock_list = []
    self.sw_list = []
    self.sim_list = []
    self.other_list = []
    self.slot_list = []
    self.indent = '\t'
    self.uses_blank_line = True
    self.lost_comment_list = []

  @classmethod
  def new(cls, name:str, schema:Schema = None):
    schema = schema or get_schema()
    model = cls()
    model.name = name
    model.spec_list = [Define(spec_name, value, schema.kind_type_attr.get(schema.spec_field_dict[spec_name].kind) if spec_name in schema.spec_field_dict else None) for spec_name, value in schema.new_spec_list]
    model.ip_list = [IpInstance(schema.main_core_name, schema.new_main_core)]
    return model

  @classmethod
  def from_text(cls, text:str):
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.fromstring(text, parser=parser)
    assert root.tag == 'rvx', f'root is <{root.tag}>, NOT <rvx>'
    platform = root.find('platform')
    assert platform is not None, '<platform> is NOT found'
    model = cls()
    match = re.search(r'\n([ \t]+)<platform', text)
    if match:
      model.indent = match.group(1)
    body = text[text.find('<platform'):]
    model.uses_blank_line = bool(re.search(r'>[ \t]*\n[ \t]*\n', body))
    for child in platform:
      tag = child.tag if child.tag in MANAGED_TAG_LIST else OTHER
      if tag == OTHER:
        if model.slot_list and model.slot_list[-1][0] == OTHER:
          model.slot_list[-1][1] += 1
        else:
          model.slot_list.append([OTHER, 1])
      elif tag not in [slot[0] for slot in model.slot_list]:
        model.slot_list.append([tag, 0])
      if tag == 'name':
        model.name = _text(child)
      elif tag == 'status':
        model.status = _text(child)
      elif tag == 'spec':
        model.spec_list += model._read_define_list(child, 'spec')
      elif tag == 'clock_info':
        model.clock_list += model._read_define_list(child, 'clock_info')
      elif tag == 'ip_instance':
        model.ip_list.append(model._read_ip(child))
      elif tag in ('sw_define', 'sim_define'):
        entry_list = model.sw_list if tag == 'sw_define' else model.sim_list
        for each in child:
          if model._is_comment(each, tag):
            continue
          entry_list.append(Define(each.tag, _text(each), each.get('type')))
      else:
        model.other_list.append(child)
    return model

  def _is_comment(self, element, where:str):
    if element.tag is ET.Comment:
      self.lost_comment_list.append(where)
      return True
    return False

  def _read_define_list(self, element, where:str):
    define_list = []
    for each in element:
      if self._is_comment(each, where):
        continue
      if each.tag != 'define':
        raise ValueError(f'<{each.tag}> in <{where}> is NOT supported')
      value = each.find('value')
      define_list.append(Define(_text(each.find('name')), _text(value), None if value is None else value.get('type')))
    return define_list

  def _read_ip(self, element):
    ip = IpInstance()
    for each in element:
      if self._is_comment(each, 'ip_instance'):
        continue
      if each.tag == 'name':
        ip.name = _text(each)
      elif each.tag == 'library_name':
        ip.library_name = _text(each)
      elif each.tag == 'domain':
        ip.domain = _text(each)
      elif each.tag == 'parameter':
        ip.parameter_list.append((_text(each.find('id')), _text(each.find('value'))))
      else:
        raise ValueError(f'<{each.tag}> in <ip_instance> is NOT supported')
    return ip

  def get_spec(self, name:str):
    for define in self.spec_list:
      if define.name == name:
        return define
    return None

  def to_text(self):
    section_dict = {
      'name': [_leaf('name', self.name)],
      'status': [_leaf('status', self.status)],
      'spec': [_define_section('spec', self.spec_list)],
      'ip_instance': [_ip_element(ip) for ip in self.ip_list],
      'clock_info': [_define_section('clock_info', self.clock_list)] if self.clock_list else [],
      'sw_define': [_entry_section('sw_define', self.sw_list)] if self.sw_list else [],
      'sim_define': [_entry_section('sim_define', self.sim_list)] if self.sim_list else [],
    }
    order = [tuple(slot) for slot in self.slot_list]
    for tag in MANAGED_TAG_LIST:
      if tag not in [slot[0] for slot in order]:
        index = MANAGED_TAG_LIST.index(tag)
        position = len(order)
        for i, (each, _) in enumerate(order):
          if each in MANAGED_TAG_LIST and MANAGED_TAG_LIST.index(each) > index:
            position = i
            break
        order.insert(position, (tag, 0))
    other_count_list = [count for tag, count in order if tag == OTHER]
    if sum(other_count_list) != len(self.other_list):
      other_count_list = [len(self.other_list)] + [0] * (len(other_count_list) - 1)
      if not other_count_list:
        order.append((OTHER, 0))
        other_count_list = [len(self.other_list)]
    other_index = 0
    line_list = ['<?xml version="1.0" ?>', '<rvx>', f'{self.indent}<platform>']
    for tag, _ in order:
      if tag == OTHER:
        count = other_count_list.pop(0)
        element_list = self.other_list[other_index:other_index+count]
        other_index += count
      else:
        element_list = section_dict[tag]
      for element in element_list:
        _write(element, 2, self.indent, line_list)
        if self.uses_blank_line and tag not in ('name',) and element.tag in ('ip_instance',) and element is not element_list[-1]:
          line_list.append('')
      if element_list and self.uses_blank_line and tag != 'name':
        line_list.append('')
    line_list += [f'{self.indent}</platform>', '</rvx>', '']
    return '\n'.join(line_list)

  def validate(self, path:Path = None, schema:Schema = None):
    schema = schema or get_schema()
    error_list = []
    warning_list = []
    if not self.name:
      error_list.append('platform name is empty')
    elif path and path.stem != self.name:
      warning_list.append(f'platform name "{self.name}" differs from the file name "{path.name}"')
    main_core_list = [ip for ip in self.ip_list if ip.name == schema.main_core_name]
    if not main_core_list or not main_core_list[0].library_name:
      error_list.append(f'{schema.main_core_name} (main core) is NOT defined')
    name_set = set()
    for ip in self.ip_list:
      if not ip.name or not ip.library_name:
        error_list.append(f'ip instance "{ip.name}" needs both a name and a library name')
      if ip.name in name_set:
        error_list.append(f'ip instance "{ip.name}" is duplicated')
      name_set.add(ip.name)
      id_set = set()
      for id, _ in ip.parameter_list:
        if not id or id in id_set:
          error_list.append(f'ip instance "{ip.name}" has an empty or duplicated parameter "{id}"')
        id_set.add(id)
    spec_dict = {}
    for define in self.spec_list:
      if not define.name:
        error_list.append('a spec define has no name')
        continue
      if define.name in spec_dict:
        error_list.append(f'spec "{define.name}" is duplicated')
      spec_dict[define.name] = define
      if define.name in schema.forbidden_spec_set:
        error_list.append(f'spec "{define.name}" is NOT allowed')
      field = schema.spec_field_dict.get(define.name)
      message = _check_value(field.kind if field else define.type, define.value)
      if message:
        error_list.append(f'spec "{define.name}": {message}')
      if define.name.startswith('use_'):
        warning_list.append(f'spec "{define.name}" will be deprecated: use sw_define')
    for one, another in schema.exclusive_spec_list:
      if all(name in spec_dict and spec_dict[name].value == 'True' for name in (one, another)):
        error_list.append(f'"{one}" and "{another}" can NOT be True together')
    if 'num_core_user' in spec_dict and spec_dict['num_core_user'].value.isdigit() and int(spec_dict['num_core_user'].value) < 1:
      error_list.append('num_core_user must be 1 or more')
    clock_name_set = {define.name for define in self.clock_list}
    seen = set()
    for define in self.clock_list:
      if not define.name or define.name in seen:
        error_list.append(f'clock "{define.name}" is empty or duplicated')
      seen.add(define.name)
      if define.type == 'equal' and define.value not in clock_name_set:
        if define.value not in schema.builtin_clock_set:
          error_list.append(f'clock "{define.name}" equals an unknown clock "{define.value}"')
      elif define.type in ('dec', 'external') and _check_value('dec', define.value):
        error_list.append(f'clock "{define.name}" needs a decimal value in Hz')
    for tag, entry_list in (('sw_define', self.sw_list), ('sim_define', self.sim_list)):
      seen = set()
      for entry in entry_list:
        if not re.fullmatch(r'[A-Za-z_][\w.-]*', entry.name or ''):
          error_list.append(f'{tag} "{entry.name}" is NOT a valid name')
        elif entry.name in seen:
          warning_list.append(f'{tag} "{entry.name}" is duplicated')
        seen.add(entry.name)
        message = _check_value(entry.type, entry.value)
        if message:
          error_list.append(f'{tag} "{entry.name}": {message}')
    return error_list, warning_list

def other_to_text(element_list:list, indent:str = '\t'):
  line_list = []
  for element in element_list:
    _write(element, 0, indent, line_list)
  return '\n'.join(line_list)

def text_to_other(text:str):
  parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
  root = ET.fromstring(f'<other>{text}</other>', parser=parser)
  for child in root:
    if child.tag in MANAGED_TAG_LIST:
      raise ValueError(f'<{child.tag}> is edited in its own tab')
  return list(root)

def _check_value(kind, value:str):
  if kind == 'bool' and value not in ('True', 'False'):
    return f'"{value}" is NOT True or False'
  if kind == 'int' and not value.isdigit():
    return f'"{value}" is NOT a number'
  if kind in ('dec', 'hex') and not re.fullmatch(r'0x[0-9a-fA-F]+|\d+', value):
    return f'"{value}" is NOT a number'
  if kind == 'byte' and not re.fullmatch(r'(0x[0-9a-fA-F]+|\d+)\s*(kB|kbyte|MB|byte)?', value):
    return f'"{value}" is NOT a size (e.g. 128kB)'
  return None

def _text(element):
  if element is None or element.text is None:
    return ''
  return element.text.strip()

def _leaf(tag:str, text:str, type=None):
  element = ET.Element(tag)
  if type:
    element.set('type', type)
  element.text = text
  return element

def _define_section(tag:str, define_list:list):
  section = ET.Element(tag)
  for define in define_list:
    element = ET.SubElement(section, 'define')
    element.append(_leaf('name', define.name))
    element.append(_leaf('value', define.value, define.type))
  return section

def _entry_section(tag:str, entry_list:list):
  section = ET.Element(tag)
  for entry in entry_list:
    section.append(_leaf(entry.name, entry.value, entry.type))
  return section

def _ip_element(ip:IpInstance):
  element = ET.Element('ip_instance')
  element.append(_leaf('name', ip.name))
  element.append(_leaf('library_name', ip.library_name))
  for id, value in ip.parameter_list:
    parameter = ET.SubElement(element, 'parameter')
    parameter.append(_leaf('id', id))
    parameter.append(_leaf('value', value))
  if ip.domain is not None:
    element.append(_leaf('domain', ip.domain))
  return element

def _write(element, level:int, indent:str, line_list:list):
  prefix = indent * level
  if element.tag is ET.Comment:
    line_list.append(f'{prefix}<!--{element.text}-->')
    return
  attr = ''.join(f' {key}={quoteattr(value)}' for key, value in element.attrib.items())
  text = (element.text or '').strip()
  if len(element) == 0:
    line_list.append(f'{prefix}<{element.tag}{attr}>{escape(text)}</{element.tag}>')
    return
  line_list.append(f'{prefix}<{element.tag}{attr}>' + escape(text))
  for child in element:
    _write(child, level+1, indent, line_list)
  line_list.append(f'{prefix}</{element.tag}>')
