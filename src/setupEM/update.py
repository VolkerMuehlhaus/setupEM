########################################################################
#
# Copyright 2026 Volker Muehlhaus and IHP PDK Authors
#
# Licensed under the GNU General Public License, Version 3.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#    https://www.gnu.org/licenses/gpl-3.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
########################################################################
"""A newer setupEM: is there one on PyPI, can it be installed here, and the update itself. No Qt.

The window Help > Version information (version_window.py) asks installed(), newest() and why_not(). Its button closes
setupEM (or setupThermal) and runs this file as a program of its own, because Windows doesn't replace the start programs
while they run:

    python update.py [--program setupThermal] [--wait PID] [--pause] [--open FILE [--edit-script]] setupEM==0.29.0 ...

  1. waits until the windows of setupEM are closed (Windows)
  2. installs exactly these versions with pip
  3. starts setupEM or setupThermal, with the settings file or model script that was open

The program part needs only the standard library: the packages change while it runs.
"""

import argparse
import importlib.metadata
import importlib.util
import json
import os
import subprocess
import sys
import sysconfig
import time

OWN = ("setupEM", "gds2palace", "gds_prepare_for_EM")
OPTIONAL = ("snp2le",)          # used by Model Fit, updated if it is installed
SHOWN = ("palace-solver",)      # Palace as a pip package (Linux without sudo): shown, but never updated from here
PROGRAMS = ("setupEM", "setupThermal", "stackupEditor", "resultViewer", "fieldViewer")
WINDOWS = sys.platform == "win32"

WORKING_COPY = "Not installed from PyPI, but from a folder or repository: {}. Update from there."
NOT_WRITABLE = "You can't change this installation. Ask the person who installed it for an update."
NO_PIP = "This Python environment has no pip. Update setupEM with the program that made the environment."


# ------------------------------------------------------------------------------------------------ for the version window

def installed():
    """{package: version} of what is installed. The own ones: what runs now. The version that pip noted is an old one in
    an editable installation whose repository has moved on."""
    if __package__ in (None, ""):
        from cli_common import package_version
    else:
        from .cli_common import package_version
    found = {OWN[0]: package_version()}
    for name in OWN[1:] + OPTIONAL + SHOWN:
        try:
            found[name] = importlib.import_module(name).__version__ if name in OWN else importlib.metadata.version(name)
        except (ImportError, AttributeError):       # PackageNotFoundError is an ImportError
            continue
    return found


def newest(name, timeout=5):
    """The newest version on PyPI that this Python can use, None if there is none. Raises an exception without internet."""
    import requests
    from packaging.specifiers import SpecifierSet
    answer = requests.get(f"https://pypi.org/pypi/{name}/json", timeout=timeout)
    answer.raise_for_status()
    info = answer.json()["info"]
    python = ".".join(str(number) for number in sys.version_info[:3])
    if info.get("yanked") or not SpecifierSet(info.get("requires_python") or "").contains(python, prereleases=True):
        return None
    return info["version"]


def newer(have, latest):
    """What is newer, as pip wants it: ["setupEM==0.29.0", ...]. Both are {package: version}."""
    from packaging.version import Version
    return [f"{name}=={latest[name]}" for name in have
            if latest.get(name) and Version(latest[name]) > Version(have[name])]


def from_folder(name):
    """True if a package was installed from a folder or a repository, or runs without an installation."""
    try:
        source = importlib.metadata.distribution(name).read_text("direct_url.json")
    except importlib.metadata.PackageNotFoundError:
        return True
    source = json.loads(source) if source else {}
    return "dir_info" in source or "vcs_info" in source


def why_not():
    """Why setupEM can't update itself here, "" if it can."""
    folders = [name for name in OWN if from_folder(name)]
    if folders:
        return WORKING_COPY.format(", ".join(folders))
    if not os.access(sysconfig.get_path("purelib"), os.W_OK):
        return NOT_WRITABLE
    if importlib.util.find_spec("pip") is None:
        return NO_PIP
    return ""


def command(packages, program="setupEM", model=None, own_window=False):
    """The command line that runs the update. model: (file, True for a model script edited in place) or None."""
    line = [sys.executable, "-u", os.path.abspath(__file__), "--program", program]
    if own_window:
        line += ["--wait", str(os.getpid()), "--pause"]
    if model:
        line += ["--open", model[0]] + (["--edit-script"] if model[1] else [])
    return line + list(packages)


# ------------------------------------------------------------------------------------------------------ the update itself

def start_program(name):
    """The start program in this Python environment"""
    return os.path.join(sysconfig.get_path("scripts"), name + (".exe" if WINDOWS else ""))


def is_running(pid):
    """Windows: is this process still there?"""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.OpenProcess(0x00100000, False, pid)       # SYNCHRONIZE
    if not handle:
        return False
    try:
        return kernel32.WaitForSingleObject(handle, 0) == 0x102     # WAIT_TIMEOUT
    finally:
        kernel32.CloseHandle(handle)


def programs_in_use():
    """Windows: the start programs of setupEM that are running. Windows doesn't let anyone write to them."""
    used = []
    for name in PROGRAMS:
        try:
            with open(start_program(name), "r+b"):
                pass
        except PermissionError:
            used.append(name)
        except OSError:
            pass
    return used


def wait_until_closed(pid, program="setupEM", patience=3):
    told, start = None, time.monotonic()
    while True:
        used = programs_in_use() or ([program] if is_running(pid) else [])
        if not used:
            return
        if used != told and time.monotonic() - start > patience:
            print(f"Still open: {', '.join(used)}. The update starts when all their windows are closed,\n"
                  "also the Stackup Editor and the viewers.", flush=True)
            told = used
        time.sleep(0.3)


def update(packages, program="setupEM", model=None):
    """0 if the new version is installed and started"""
    print("Updating: " + ", ".join(package.replace("==", " ") for package in packages) + "\n", flush=True)
    pip = [sys.executable, "-m", "pip", "install", "--no-input", "--disable-pip-version-check", *packages]
    if subprocess.run(pip, stdin=subprocess.DEVNULL).returncode:
        print("\nERROR: the update did not work, see above. If the version was not found: a new one takes some minutes "
              "until\neverybody can get it, try again later.", flush=True)
        return 1
    line = [start_program(program)]
    if not os.path.isfile(line[0]):
        line = [sys.executable, "-m", f"setupEM.{program}"]
    if model and os.path.isfile(model[0]):
        line += ["-simcfg", model[0]] + (["--continue-with-script"] if model[1] else [])
    print(f"\nDone. {program} starts again.", flush=True)
    own = {"creationflags": subprocess.CREATE_NEW_CONSOLE} if WINDOWS else {
        "start_new_session": True, "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    subprocess.Popen(line, **own)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="update.py", description="Update setupEM. Started by Help > Version information.")
    parser.add_argument("--program", choices=PROGRAMS[:2], default="setupEM", help="what to start afterwards")
    parser.add_argument("--wait", type=int, metavar="PID", help="Windows: first wait until this program is closed")
    parser.add_argument("--pause", action="store_true", help="after an error, wait for Enter before the window closes")
    parser.add_argument("--open", metavar="FILE", help="settings file or model script to open afterwards")
    parser.add_argument("--edit-script", action="store_true", help="--open is a model script to edit in place")
    parser.add_argument("packages", nargs="+", metavar="PACKAGE==VERSION")
    args = parser.parse_args(argv)
    try:
        if args.wait and WINDOWS:
            wait_until_closed(args.wait, args.program)
        code = update(args.packages, args.program, (args.open, args.edit_script) if args.open else None)
    except KeyboardInterrupt:
        code = 1
    except OSError as error:
        print(f"\nERROR: {error}", flush=True)
        code = 1
    if code and args.pause:
        input("\nPress Enter to close this window.")
    return code


if __name__ == "__main__":
    sys.exit(main())
