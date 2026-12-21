import queue
import argparse
import threading
import tkinter as tk
import tkinter.font as tkFont
import import_util

from pathlib import *
from os_util import run_shell_cmd_with_terminal
from gui_util import *

class BriefGui:
  def __init__(self, path:Path, is_adv:bool, font_size):
    self.is_adv = is_adv
    self.font_size = font_size
    self.process = None
    self.output_queue = queue.Queue()
    self.root = tk.Tk()
    self.root.protocol('WM_DELETE_WINDOW', self.close)
    self.font_style = tkFont.Font(family='Arial', size=16)
    self.log_font = tkFont.Font(family='Courier', size=11)
    self.root.columnconfigure(0, weight=1)
    self.root.rowconfigure(1, weight=1)
    self.control_frame = tk.Frame(self.root)
    self.control_frame.grid(row=0, column=0, sticky='nwe')
    self.build_log_frame()
    self.run_button_list = []
    self.open(path)
    self.root.after(100, self.poll_output)

  def build_log_frame(self):
    log_frame = tk.Frame(self.root)
    log_frame.grid(row=1, column=0, sticky='nswe', padx=5, pady=5)
    log_frame.columnconfigure(0, weight=1)
    log_frame.rowconfigure(1, weight=1)
    bar = tk.Frame(log_frame)
    bar.grid(row=0, column=0, columnspan=2, sticky='we')
    self.status_label = tk.Label(bar, text='Idle', anchor='w')
    self.status_label.pack(side='left', fill='x', expand=True)
    tk.Button(bar, text='Clear', command=lambda: self.log_text.delete('1.0', 'end')).pack(side='right')
    self.stop_button = tk.Button(bar, text='Stop', command=self.stop, state='disabled')
    self.stop_button.pack(side='right')
    self.log_text = tk.Text(log_frame, height=20, width=100, font=self.log_font, wrap='none')
    self.log_text.grid(row=1, column=0, sticky='nswe')
    yscroll = tk.Scrollbar(log_frame, command=self.log_text.yview)
    yscroll.grid(row=1, column=1, sticky='ns')
    xscroll = tk.Scrollbar(log_frame, orient='horizontal', command=self.log_text.xview)
    xscroll.grid(row=2, column=0, sticky='we')
    self.log_text.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)

  def append_log(self, text:str):
    at_end = self.log_text.yview()[1] >= 0.999
    self.log_text.insert('end', text)
    if at_end:
      self.log_text.see('end')

  def open(self, path:Path):
    info = get_gui_info(path)
    if info is None:
      self.append_log(f'[ERROR] no brief gui at {path}\n')
      return
    self.path = path
    self.font_style.configure(size=get_font_size(info, self.font_size) or 16)
    self.root.title(('RVX Brief GUI with Advanced Feature' if self.is_adv else 'RVX Brief GUI') + f' - {path.name}')
    self.terminal_command_set = set(info.get('TERM_CMD', []))
    self.info = info
    command_list = info['CMD_ALL'] if self.is_adv else info['CMD']
    self.build_control(command_list, get_cmd_para_dict(info))

  def refresh(self):
    self.open(self.path)

  def build_control(self, command_list:list, cmd_para_dict:dict):
    for child in self.control_frame.winfo_children():
      child.destroy()
    self.run_button_list = []
    frame = self.control_frame
    font_style = self.font_style
    column_size = max(1, len(command_list))
    row_index = 0

    def add_full_row(widget):
      nonlocal row_index
      widget.grid(row=row_index, column=0, columnspan=column_size, sticky='we', padx=5, pady=1)
      row_index += 1

    def add_hline(height):
      add_full_row(tk.Frame(frame, height=height, bd=1, relief='sunken', bg='black'))

    add_full_row(tk.Label(frame, text=self.path, font=font_style))
    add_hline(2)

    entry_dict = {}
    cmd_row_max = 1
    for i, command in enumerate(command_list):
      def execute(command=command):
        make_arg_list = []
        for para in cmd_para_dict[command]:
          value = entry_dict[(command,para)].get()
          if value:
            make_arg_list.append(f'{para}={value}')
        self.run(command, make_arg_list)
      button = tk.Button(frame, text=command, command=execute, font=font_style)
      button.grid(row=row_index, column=i, padx=5, pady=1)
      self.run_button_list.append(button)
      for j, para in enumerate(cmd_para_dict[command]):
        tk.Label(frame, text=para, font=font_style).grid(row=row_index+1+j*2, column=i, sticky='we', padx=5, pady=1)
        entry = tk.Entry(frame, width=10, font=font_style)
        entry.grid(row=row_index+2+j*2, column=i, sticky='we', padx=5, pady=1)
        entry_dict[(command,para)] = entry
      cmd_row_max = max(cmd_row_max, 1+len(cmd_para_dict[command])*2)
    row_index += cmd_row_max

    app_frame = self.build_app_frame(frame)
    if app_frame:
      add_hline(5)
      add_full_row(app_frame)

    add_hline(5)
    add_full_row(tk.Button(frame, text='Refresh', command=self.refresh, font=font_style))
    if self.is_adv:
      for text, target in (('Update Makefile','update_makefile'), ('Update Makefile Recursively','update_makefiles')):
        button = tk.Button(frame, text=text, command=lambda target=target: self.run(target, []), font=font_style)
        add_full_row(button)
        self.run_button_list.append(button)
    add_hline(5)

    parent_path, subpath_list = get_move_list(self.path)
    if parent_path:
      add_full_row(tk.Button(frame, text='Parent: Go', command=lambda: self.move(parent_path), font=font_style))
    else:
      add_full_row(tk.Button(frame, text='Parent: N/A', font=font_style))
    for subpath in subpath_list:
      text = str(subpath).replace(str(self.path.parent),'.')
      add_full_row(tk.Button(frame, text=text, command=lambda subpath=subpath: self.move(subpath), font=font_style))
    self.update_button_state()

  def build_app_frame(self, parent):
    app_list = get_app_list(self.info)
    cmd_list = get_app_cmd_list(self.info, self.is_adv)
    if not (app_list and cmd_list):
      return None
    frame = tk.Frame(parent)
    font_style = self.font_style
    app_label_list = [tk.Label(frame, text=app, font=font_style) for app in app_list]
    cmd_label_list = [tk.Label(frame, text=cmd, font=font_style) for cmd in cmd_list]
    for i, label in enumerate(app_label_list):
      label.grid(row=0, column=i+1, padx=5, pady=1)
    for j, label in enumerate(cmd_label_list):
      label.grid(row=j+1, column=0, sticky='w', padx=5, pady=1)
    button_table = []
    for j, cmd in enumerate(cmd_list):
      row = []
      for i, app in enumerate(app_list):
        button = tk.Button(frame, text='O', font=font_style, command=lambda app=app, cmd=cmd: self.run(f'{app}.{cmd}', [], get_app_cmd_path(self.path, cmd), cmd))
        button.grid(row=j+1, column=i+1, padx=5, pady=1)
        row.append(button)
        self.run_button_list.append(button)
      button_table.append(row)
    for i in range(len(app_list)+1):
      frame.grid_columnconfigure(i, weight=1)
    label_bg = app_label_list[0].cget('bg')
    button_bg = button_table[0][0].cget('bg')
    def set_highlight(i, j, is_on):
      app_label_list[i].configure(bg='#cce5ff' if is_on else label_bg)
      cmd_label_list[j].configure(bg='#cce5ff' if is_on else label_bg)
      for button in [row[i] for row in button_table] + button_table[j]:
        button.configure(bg='#cce5ff' if is_on else button_bg)
    for j, row in enumerate(button_table):
      for i, button in enumerate(row):
        button.bind('<Enter>', lambda event, i=i, j=j: set_highlight(i, j, True))
        button.bind('<Leave>', lambda event, i=i, j=j: set_highlight(i, j, False))
    return frame

  def move(self, path:Path):
    if self.process:
      self.append_log('[INFO] wait until the running command ends\n')
      return
    self.open(path)

  def update_button_state(self):
    is_running = self.process is not None
    for button in self.run_button_list:
      button.configure(state='disabled' if is_running else 'normal')
    self.stop_button.configure(state='normal' if is_running else 'disabled')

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
    self.log_text.see('end')
    self.process = start_process(cmd, cwd)
    self.running_target = target
    self.status_label.configure(text=f'Running: {target}')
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
    self.root.after(100, self.poll_output)

  def finish(self, process):
    rc = process.returncode
    self.append_log(f'[END] {self.running_target} (rc={rc})\n')
    self.status_label.configure(text=f'Done: {self.running_target} (rc={rc})')
    self.process = None
    self.refresh()

  def stop(self):
    if not self.process:
      return
    self.append_log('[STOP]\n')
    stop_process(self.process)

  def close(self):
    self.stop()
    self.root.destroy()

  def mainloop(self):
    self.root.mainloop()

if __name__ == '__main__':
  parser = argparse.ArgumentParser(description='RVX Brief GUI')
  parser.add_argument('-path', '-p', help='Makefile path')
  parser.add_argument('-font', '-f', help='Font')
  parser.add_argument('--adv', action="store_true", help='if advanced')
  parser.add_argument('--detach', action="store_true", help='run in background')
  args = parser.parse_args()

  assert args.path
  makefile_path = Path(args.path).resolve().absolute()
  assert makefile_path.is_dir(), makefile_path

  if args.detach:
    detach_self(__file__, makefile_path, args.font, args.adv)
  else:
    BriefGui(makefile_path, args.adv, args.font).mainloop()
