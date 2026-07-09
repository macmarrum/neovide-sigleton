#!/usr/bin/env python3
import os
import subprocess
import sys
import time

import psutil
from nvim_remote.nvr import Nvr  # https://github.com/1995parham/nvim-remote
from xdo import Xdo  # https://github.com/user202729/python-libxdo-ng

SERVER = os.path.join(os.environ.get('XDG_RUNTIME_DIR', '/tmp'), f"nvim-neovide-{os.getuid()}.sock")
NEOVIDE_CMD = ('neovide', '--server', SERVER)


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


def start_server_and_gui(nvr: Nvr):
    # Mimics: nvim --headless --listen "$SERVER" >/dev/null 2>&1 &
    subprocess.Popen(
        ('nvim', '--headless', '--listen', SERVER),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True
    )
    for _ in range(50):
        try:
            if is_server_up(nvr):
                break
        except _AutokeyFirstRunRuntimeError:
            time.sleep(0.05)  #TODO if it turns out it's not enough time
            break
        time.sleep(0.02)
    # Mimics: nohup "${NEOVIDE_SERVER_CMD[@]}" >/dev/null 2>&1 &
    subprocess.Popen(
        NEOVIDE_CMD,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True
    )


def close_leftover_blank_tab(nvr: Nvr):
    # Mimics: nvr --nostart --servername "$SERVER" --remote-expr '...'
    expr = r'execute("if tabpagenr(\"$\") > 1 && bufname(tabpagebuflist(1)[0]) ==# \"\" && !getbufvar(tabpagebuflist(1)[0], \"&modified\") && join(getbufline(tabpagebuflist(1)[0], 1, \"$\"), \"\") ==# \"\" | tabclose 1 | endif")'
    try:
        nvr.server.eval(expr)
    except Exception as e:
        print(f"close_leftover_blank_tab — {type(e).__name__}: {e}")
        pass


def raise_neovide_window():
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
    xdo_inst = Xdo()
    win_ids = []
    if pid:
        # Mimics: xdotool search --pid "$pid"
        try:
            win_ids = xdo_inst.search_windows(pid=pid)
        except Exception as e:
            print(f"raise_neovide_window (pid) — {type(e).__name__}: {e}")
            pass
    if not win_ids:
        # Mimics: xdotool search --onlyvisible --class "neovide"
        try:
            win_ids = xdo_inst.search_windows(winclass=b'neovide', only_visible=True)
        except Exception as e:
            print(f"raise_neovide_window (not win_ids) — {type(e).__name__}: {e}")
            pass
    for win in win_ids:
        try:
            # Mimics: xdotool windowactivate "$win_id"
            xdo_inst.activate_window(win)
        except Exception as e:
            print(f"raise_neovide_window (win in win_ids) — {type(e).__name__}: {e}")
            pass


def raise_and_open_files_as_tabs(nvr: Nvr, args, fresh_start):
    raise_neovide_window()
    if not args:
        return
    if nvr.server:  # _AutokeyFirstRunRuntimeError -> no server
        # Mimics: nvr --nostart --servername "$SERVER" --remote-tab "${ARGS[@]}"
        nvr.execute(args, cmd='tabedit')
        if fresh_start:
            close_leftover_blank_tab(nvr)


def main(argv=None):
    argv = argv or sys.argv[1:]
    fresh_start = False
    nvr = Nvr(SERVER)
    try:
        if not is_server_up(nvr):
            fresh_start = True
            start_server_and_gui(nvr)
    except _AutokeyFirstRunRuntimeError:
        pass
    raise_and_open_files_as_tabs(nvr, argv, fresh_start)


if __name__ == '__main__':
    main()
