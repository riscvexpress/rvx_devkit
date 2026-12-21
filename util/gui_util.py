import os
import re
import sys
import select
import signal
import tempfile
import subprocess

from pathlib import Path
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

ANSI_ESCAPE = re.compile(r'\x1b\[[0-9;?]*[A-Za-z]')

def get_gui_info(path:Path):
  if not (path and path.is_dir() and (path / 'Makefile').is_file()):
    return None
  result = subprocess.run(['make', '--no-print-directory', '_gui_info'], cwd=path, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
  if result.returncode != 0:
    return None
  info = {}
  for line in result.stdout.splitlines():
    key, sep, value = line.partition('=')
    if sep and key.startswith('RVX_GUI_'):
      info[key[8:]] = value.split()
  if 'CMD' not in info:
    return None
  return info

def check_if_path_has_brief_gui(path:Path):
  return get_gui_info(path) is not None

def get_cmd_para_dict(info:dict):
  cmd_para_dict = defaultdict(list)
  for cmd_para in info.get('CMD_PARA', []):
    cmd, para = cmd_para.split(':')
    cmd_para_dict[cmd].append(para)
  return cmd_para_dict

def get_font_size(info:dict, font_size=None):
  if font_size:
    return int(font_size)
  if info.get('FONT'):
    return int(info['FONT'][0])
  return None

FIRST_APP_LIST = ('hello', 'flash_server')
APP_DEV_CMD_LIST = ('reimport_app', 'backup_app')

def get_app_list(info:dict):
  app_list = info.get('APP', [])
  return [app for app in FIRST_APP_LIST if app in app_list] + sorted(app for app in app_list if app not in FIRST_APP_LIST)

def get_app_cmd_list(info:dict, is_adv:bool):
  cmd_list = list(info.get('APP_CMD', []))
  if cmd_list and is_adv:
    cmd_list += APP_DEV_CMD_LIST
  return cmd_list

def get_app_cmd_path(path:Path, cmd:str):
  return path.parent / 'app' if cmd in APP_DEV_CMD_LIST else path

def get_move_list(path:Path):
  parent_path = path.parent
  subpath_list = [subpath for subpath in sorted(path.glob('*')) if subpath.is_dir()]
  with ThreadPoolExecutor(max_workers=16) as executor:
    has_gui_list = list(executor.map(check_if_path_has_brief_gui, [parent_path]+subpath_list))
  parent = parent_path if has_gui_list[0] else None
  sub_list = [subpath for subpath, has_gui in zip(subpath_list, has_gui_list[1:]) if has_gui]
  return parent, sub_list

def get_make_cmd(target:str, make_arg_list:list):
  return ['make', '--no-print-directory', target] + make_arg_list

def start_process(cmd:list, cwd:Path):
  kwargs = {'start_new_session': True} if os.name == 'posix' else {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP}
  return subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace', bufsize=1, **kwargs)

def stop_process(process):
  try:
    if os.name == 'posix':
      os.killpg(process.pid, signal.SIGTERM)
    else:
      process.send_signal(signal.CTRL_BREAK_EVENT)
  except (ProcessLookupError, OSError):
    pass

READY_FD_ENV = 'RVX_GUI_READY_FD'

def notify_ready():
  fd = os.environ.pop(READY_FD_ENV, None)
  if fd:
    try:
      os.write(int(fd), b'1')
      os.close(int(fd))
    except OSError:
      pass

def detach_self(script:str, path:Path, font, is_adv:bool, waits_ready:bool = False, timeout:float = 30):
  cmd = [sys.executable, script, '-p', str(path)]
  if font:
    cmd += ['-f', str(font)]
  if is_adv:
    cmd.append('--adv')
  return detach(cmd, waits_ready, timeout)

def detach(cmd:list, waits_ready:bool = False, timeout:float = 30):
  if os.name != 'posix':
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    return True
  if not waits_ready:
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return True
  read_fd, write_fd = os.pipe()
  env = dict(os.environ, **{READY_FD_ENV: str(write_fd)})
  with tempfile.TemporaryFile() as error_file:
    process = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=error_file, start_new_session=True, pass_fds=(write_fd,), env=env)
    os.close(write_fd)
    is_ready = False
    if select.select([read_fd], [], [], timeout)[0]:
      is_ready = os.read(read_fd, 1) == b'1'
    else:
      is_ready = process.poll() is None
    os.close(read_fd)
    if not is_ready:
      process.wait()
      error_file.seek(0)
      print(error_file.read().decode(errors='replace').rstrip())
  return is_ready
