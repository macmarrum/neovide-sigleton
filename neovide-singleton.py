#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 macmarrum (at) outlook (dot) ie
# SPDX-License-Identifier: Apache-2.0
from __future__ import annotations

import os
import subprocess
import sys
import time
from typing import Any, Final

import psutil  # BSD-3-Clause
from nvim_remote.nvr import Nvr  # https://github.com/1995parham/nvim-remote  MIT

if os.environ.get('WAYLAND_DISPLAY'):
    if os.environ.get('XDG_SESSION_DESKTOP') == 'COSMIC':
        try:
            from cosmic_ext_window_helper import Helper  # MIT
        except ImportError:
            Helper = None
else:
    try:
        from xdo import Xdo  # https://github.com/user202729/python-libxdo-ng  BSD-3-Clause
    except ImportError:
        Xdo = None

SERVER: Final = os.path.join(os.environ.get('XDG_RUNTIME_DIR', '/tmp'), f"nvim-neovide-{os.getuid()}.sock")
NVIM_CMD: Final = ('nvim', '--headless', '--listen', SERVER)
NEOVIDE_CMD: Final = ('neovide', '--server', SERVER)


class _AutokeyFirstRunRuntimeError(BaseException):
    pass


def is_server_up(nvr: Nvr):
    try:
        if not nvr.server:
            nvr.attach()
        if nvr.server:
            # Mimics: nvr --remote-expr "1"
            nvr.server.eval("1")
            return True
    except RuntimeError as e:
        if e.args[0] == 'set_wakeup_fd only works in main thread of the main interpreter':
            raise _AutokeyFirstRunRuntimeError()
    except Exception as e:
        print(f"is_server_up — {type(e).__name__}: {e}")
    return False


def start_server(nvr: Nvr):
    # Mimics: nvim --headless --listen "$SERVER" >/dev/null 2>&1 &
    subprocess.Popen(NVIM_CMD, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    for _ in range(50):
        try:
            if is_server_up(nvr):
                break
        except _AutokeyFirstRunRuntimeError:
            time.sleep(0.05)  # TODO if it turns out it's not enough time
            break
        time.sleep(0.02)


def start_gui():
    # Mimics: nohup "${NEOVIDE_SERVER_CMD[@]}" >/dev/null 2>&1 &
    subprocess.Popen(NEOVIDE_CMD, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def close_leftover_blank_tab(nvr: Nvr):
    # Mimics: nvr --nostart --servername "$SERVER" --remote-expr '...'
    expr = r'execute("if tabpagenr(\"$\") > 1 && bufname(tabpagebuflist(1)[0]) ==# \"\" && !getbufvar(tabpagebuflist(1)[0], \"&modified\") && join(getbufline(tabpagebuflist(1)[0], 1, \"$\"), \"\") ==# \"\" | tabclose 1 | endif")'
    try:
        nvr.server.eval(expr)
    except Exception as e:
        print(f"close_leftover_blank_tab — {type(e).__name__}: {e}")
        pass


def xdo_raise_neovide_window(pid=None):
    if not Xdo:
        return
    win_ids, xdo_inst = xdo_find_neovide_win_ids(pid)
    for win in win_ids:
        try:
            # Mimics: xdotool windowactivate "$win_id"
            xdo_inst.activate_window(win)
        except Exception as e:
            print(f"xdo_raise_neovide_window (win in win_ids) — {type(e).__name__}: {e}")
            pass


def xdo_find_neovide_win_ids(pid: int | None = None) -> tuple[list[Any], Xdo]:
    pid = pid or pgrep_neovide()
    xdo_inst = Xdo()
    win_ids = []
    if pid:
        # Mimics: xdotool search --pid "$pid"
        try:
            win_ids = xdo_inst.search_windows(pid=pid)
        except Exception as e:
            print(f"xdo_find_neovide_win_ids (pid) — {type(e).__name__}: {e}")
            pass
    if not win_ids:
        # Mimics: xdotool search --onlyvisible --class "neovide"
        try:
            win_ids = xdo_inst.search_windows(winclass=b'neovide', only_visible=True)
        except Exception as e:
            print(f"xdo_find_neovide_win_ids (not win_ids) — {type(e).__name__}: {e}")
            pass
    return win_ids, xdo_inst


def pgrep_neovide() -> Any:
    pid = None
    # Mimics: pgrep -f "${NEOVIDE_SERVER_CMD[*]}"
    cmd_str = ' '.join(NEOVIDE_CMD)
    for proc in psutil.process_iter({'pid', 'cmdline'}):
        try:
            if proc.info['cmdline'] and cmd_str in ' '.join(proc.info['cmdline']):
                pid = proc.info['pid']
                break
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return pid


def raise_and_open_files_as_tabs(nvr: Nvr, args, fresh_start, pid=None):
    if os.environ.get('WAYLAND_DISPLAY'):
        if os.environ.get('XDG_SESSION_DESKTOP') == 'COSMIC':
            cosmic_raise_neovide_window()
    else:
        xdo_raise_neovide_window(pid)
    if not args:
        return
    if nvr.server:  # _AutokeyFirstRunRuntimeError -> no server
        # Mimics: nvr --nostart --servername "$SERVER" --remote-tab "${ARGS[@]}"
        nvr.execute(args, cmd='silent tabedit')
        if fresh_start:
            close_leftover_blank_tab(nvr)


def cosmic_raise_neovide_window():
    if not Helper:
        return
    helper = Helper()
    toplevels = helper.match_toplevels('app_id="neovide" and not is_active')
    for toplevel in toplevels:
        toplevel.activate()


def wait_for_gui(nvr: Nvr, timeout: float = 1.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if nvr.server.eval('len(nvim_list_uis())') > 0:
                return True
        except Exception as e:
            print(f"wait_for_gui — {type(e).__name__}: {e}")
        time.sleep(0.02)
    print(f"wait_for_gui timed out", file=sys.stderr)
    return False


def main(argv=None):
    argv = argv or sys.argv[1:]
    fresh_start = False
    start_gui_called = False
    nvr = Nvr(SERVER)
    pid = None
    try:
        if is_server_up(nvr):
            # start gui if it isn't up ('cos it was closed/detached)
            pid = pgrep_neovide()
            if not pid:
                start_gui()
                start_gui_called = True
        else:
            fresh_start = True
            start_server(nvr)
            start_gui()
            start_gui_called = True
    except _AutokeyFirstRunRuntimeError:
        pass
    if start_gui_called:
        wait_for_gui(nvr, timeout=0.5)
    raise_and_open_files_as_tabs(nvr, argv, fresh_start, pid)
    if nvr.server:
        nvr.server.close()


if __name__ == '__main__':
    main()
