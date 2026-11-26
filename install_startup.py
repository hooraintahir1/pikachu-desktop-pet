"""
Makes Pikachu start by itself every time you log in to Windows.

Run this ONCE, with the same Python you use to run pet.py:

    python install_startup.py

To undo it:

    python install_startup.py --remove

What it does: puts a shortcut called "Pikachu Pet" in your Windows Startup folder.
The shortcut starts THIS Python's pythonw.exe (no black window) on pet.py, and
waits a few seconds so the desktop and taskbar are ready first.
It also deletes the old "start_pet.bat" shortcut from the Startup folder.
"""
import os
import socket
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PET = HERE / "pet.py"
LINK_NAME = "Pikachu Pet.lnk"
DRY_RUN = "--dry-run" in sys.argv     # only print what would happen (for testing)


def startup_folder() -> Path:
    appdata = os.environ.get("APPDATA")
    if not appdata:
        raise SystemExit("This only works on Windows (APPDATA is not set).")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def pythonw_path() -> Path:
    """pythonw.exe lives next to python.exe: runs the same Python, but with no console window."""
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    return pyw if pyw.exists() else exe


def ps_quote(text) -> str:
    """Quote text for a PowerShell single-quoted string."""
    return "'" + str(text).replace("'", "''") + "'"


def old_shortcuts(folder: Path):
    """The shortcut/bat you made by hand earlier (start_pet.bat - Shortcut.lnk etc.)."""
    if not folder.is_dir():
        return []
    return [f for f in folder.iterdir() if f.name.lower().startswith("start_pet")]


def check_packages() -> bool:
    ok = True
    for module, pip_name in (("PyQt6", "PyQt6"), ("PIL", "Pillow")):
        try:
            __import__(module)
        except ImportError:
            print(f"  !! This Python does not have {pip_name}. Run:  python -m pip install -r requirements.txt")
            ok = False
    return ok


def pet_is_running() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 8765), timeout=0.5):
            return True
    except OSError:
        return False


def remove():
    folder = startup_folder()
    for f in [folder / LINK_NAME] + old_shortcuts(folder):
        if f.exists():
            if DRY_RUN:
                print("would delete", f)
            else:
                f.unlink()
                print("deleted", f)
    print("Done. Pikachu will no longer start by itself.")


def install():
    folder = startup_folder()
    link = folder / LINK_NAME
    target = pythonw_path()

    print("Python used for startup:", target)
    print("Pet file:               ", PET)
    if not PET.exists():
        raise SystemExit(f"Can't find {PET}. Keep install_startup.py in the same folder as pet.py.")
    if not check_packages():
        print("  (fix that first, otherwise Pikachu can't start from this Python)")

    # the shortcut: target = pythonw.exe, arguments = pet.py --startup, runs minimised
    script = "\n".join([
        f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({ps_quote(link)})",
        f"$s.TargetPath = {ps_quote(target)}",
        f"$s.Arguments = {ps_quote(chr(34) + str(PET) + chr(34) + ' --startup')}",
        f"$s.WorkingDirectory = {ps_quote(HERE)}",
        "$s.WindowStyle = 7",
        "$s.Description = 'Desktop Pikachu'",
        "$s.Save()",
    ])

    if DRY_RUN:
        print("--- PowerShell that would run ---")
        print(script)
        for f in old_shortcuts(folder):
            print("would delete old shortcut", f)
        return

    folder.mkdir(parents=True, exist_ok=True)
    for f in old_shortcuts(folder):
        f.unlink()
        print("deleted old shortcut:", f.name)

    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=True)
    if not link.exists():
        raise SystemExit("PowerShell ran but the shortcut was not created.")
    print("Created:", link)
    print()
    print("Pikachu will now start by itself about", 8, "seconds after you log in.")

    if pet_is_running():
        print("Pikachu is running right now. To test the startup shortcut: right-click him -> Quit,")
        print("then run  python install_startup.py  again.")
    else:
        print("Starting him now through the shortcut, to prove it works (he appears in ~10 seconds)...")
        os.startfile(str(link))


if __name__ == "__main__":
    if "--remove" in sys.argv:
        remove()
    else:
        install()