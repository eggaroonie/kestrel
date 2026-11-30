#!/usr/bin/env python3
"""
setup_workspace.py - make a freshly cloned KestrelDev_V_0_2_SW workspace buildable.

Run it with Vitis 2024.2's Python, not plain python:

    vitis -s SW_Dev/KestrelDev_V_0_2/KestrelDev_V_0_2_SW/tools/setup_workspace.py

What it does:
  1. Rewrites the absolute paths Vitis saved into the workspace files, which
     point at whoever committed them, to this clone and this machine's Vitis.
  2. Initializes the folder as a Vitis workspace (the marker is gitignored) and
     regenerates the BSP sources for both platform domains, which git ignores.
  3. Builds Kestrel_Platform (BSPs and FSBL), then Kestrel_driver.

  4. Sets up a git filter for the files listed in ../.gitattributes, so you can
     develop and commit normally:
       - on commit, this clone's paths are written back in the committed form,
         so path-only changes don't show up in `git status`;
       - on checkout or pull, the committed paths become this clone's paths.

You can safely run it again, and should after moving the clone. Afterwards,
open the workspace in Vitis:

    vitis -w SW_Dev/KestrelDev_V_0_2/KestrelDev_V_0_2_SW
"""
import os
import re
import shutil
import subprocess
import sys

WS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # KestrelDev_V_0_2_SW
V02 = os.path.dirname(WS)                                         # KestrelDev_V_0_2
PLATFORM = "Kestrel_Platform"
APP = "Kestrel_driver"
DOMAINS = ["zynqmp_fsbl", "standalone_psu_cortexa53_0"]
VITIS_VERSION = "2024.2"

# The form these paths take in git. The git filter converts between these and
# this clone's paths.
CANONICAL_V02 = "/home/jackson/projects/kestrel/SW_Dev/KestrelDev_V_0_2"
CANONICAL_VITIS = "/tools/Xilinx/Vitis/" + VITIS_VERSION
GIT_FILTER = "kestrel-paths"

# Folders that hold no Vitis metadata: build output, captured frames, and the
# stray copy of /usr/bin under Kestrel_driver/src/src.
SKIP_DIRS = {".git", "build", "export", "logs", ".wsdata", "frames_out", "frames_png"}
SKIP_PATHS = {os.path.join(WS, APP, "src", "src")}
TEXT_EXT = {".json", ".yaml", ".yml", ".cmake", ".txt", ".pp", ".ini", ".tcl", ".py", ".spec"}

# An absolute path starts at the beginning of a line or right after a quote,
# whitespace, '=', ':', ';', '[', '(' or ','. It can't contain ';' or ':', so
# a match never runs across a CMake or PATH-style list.
START = r"""(?:^|(?<=[\s"'=:;\[(,]))"""
PATH_CHARS = r"""[^\s"';:]"""
# <anything>/KestrelDev_V_0_2 followed by /KestrelDev_V_0_2_SW or _HDL
REPO_RE = re.compile(START + "/" + PATH_CHARS + r"*?/KestrelDev_V_0_2(?=/KestrelDev_V_0_2_(?:SW|HDL)\b)", re.M)
# <anything>/Vitis/2024.2 followed by /
VITIS_RE = re.compile(START + "/" + PATH_CHARS + r"*?/Vitis/" + re.escape(VITIS_VERSION) + r"(?=/)", re.M)


def check_vitis():
    vitis_root = os.environ.get("XILINX_VITIS", "")
    if not vitis_root:
        sys.exit("XILINX_VITIS is not set. Run this with:  vitis -s " + os.path.abspath(__file__))
    if os.path.basename(os.path.normpath(vitis_root)) != VITIS_VERSION:
        sys.exit(f"This workspace was made with Vitis {VITIS_VERSION}, but this is {vitis_root}.\n"
                 f"Install Vitis {VITIS_VERSION} and run the script with that version.")
    return os.path.normpath(vitis_root)


def relocate_paths(vitis_root):
    """Point stored absolute paths at this clone and this Vitis install."""
    changed = []
    me = os.path.abspath(__file__)
    for dirpath, dirnames, filenames in os.walk(WS):
        dirnames[:] = [d for d in dirnames
                       if d not in SKIP_DIRS and os.path.join(dirpath, d) not in SKIP_PATHS]
        for name in filenames:
            path = os.path.join(dirpath, name)
            if path == me:
                continue
            if os.path.splitext(name)[1] not in TEXT_EXT and not name.startswith("."):
                continue
            try:
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            except (UnicodeDecodeError, OSError):
                continue
            new = REPO_RE.sub(lambda m: V02, text)
            new = VITIS_RE.sub(lambda m: vitis_root, new)
            if new != text:
                with open(path, "w", encoding="utf-8") as f:
                    f.write(new)
                changed.append(os.path.relpath(path, WS))
    if changed:
        print(f"Updated paths in {len(changed)} file(s):")
        for p in changed:
            print("   ", p)
    else:
        print("Paths already point at this clone.")


def remove_stale_build_dirs():
    """Delete CMake build folders created at a different location.

    CMake refuses to reuse a build folder after it has moved, so this matters
    when a clone is moved. The build recreates these folders.
    """
    for dirpath, dirnames, filenames in os.walk(WS):
        dirnames[:] = [d for d in dirnames
                       if d != ".git" and os.path.join(dirpath, d) not in SKIP_PATHS]
        if "CMakeCache.txt" not in filenames:
            continue
        with open(os.path.join(dirpath, "CMakeCache.txt"), errors="replace") as f:
            m = re.search(r"^CMAKE_CACHEFILE_DIR:INTERNAL=(.*)$", f.read(), re.M)
        if m and os.path.realpath(m.group(1).strip()) != os.path.realpath(dirpath):
            print("Removing stale build folder:", os.path.relpath(dirpath, WS))
            shutil.rmtree(dirpath)
            dirnames[:] = []


def git(*args, check=True):
    return subprocess.run(["git", "-C", WS, *args], capture_output=True, text=True, check=check)


def in_git_clone():
    try:
        git("rev-parse", "--show-toplevel")
        return True
    except (OSError, subprocess.CalledProcessError):
        return False


def refresh_git_index():
    """Clear the "modified" flag on files whose only change is their paths.

    git reports a file as modified whenever its size differs from the size it
    recorded at checkout, without running the filter. Files whose paths this
    script rewrote changed size, so `git add` each one whose filtered content
    already equals the committed version. That updates the recorded size but
    stages nothing, because the content git stores is identical.
    """
    out = git("ls-files", "-s", "--", "*.json", "*.yaml", "*.pp").stdout
    path_only = []
    for line in out.splitlines():
        meta, path = line.split("\t", 1)
        blob = meta.split()[1]
        if not os.path.isfile(os.path.join(WS, path)):
            continue
        if git("hash-object", "--", path).stdout.strip() == blob:  # applies the clean filter
            path_only.append(path)
    if path_only:
        git("add", "--", *path_only)


def configure_git_filter(vitis_root):
    """Register the clean/smudge filter that .gitattributes refers to."""
    if not in_git_clone():
        print("Not inside a git clone; skipping git filter setup.")
        return
    top = git("rev-parse", "--show-toplevel").stdout.strip()
    # git runs filters from the top of the clone, so a repo-relative path keeps
    # working if the clone is moved.
    me = os.path.relpath(os.path.abspath(__file__), top)
    for quoted in (me, vitis_root):
        if "'" in quoted:
            sys.exit(f"Path contains a single quote, which the git filter can't handle: {quoted}")
    cmds = {
        "clean": f"python3 '{me}' --git-clean",
        "smudge": f"python3 '{me}' --git-smudge '{vitis_root}'",
    }
    for key, cmd in cmds.items():
        subprocess.run(["git", "-C", top, "config", f"filter.{GIT_FILTER}.{key}", cmd], check=True)
    refresh_git_index()
    print(f"Git filter '{GIT_FILTER}' configured: commits store paths as {CANONICAL_V02}")


def git_filter(mode, vitis_root=None):
    """Run as a git filter: stdin is the file content, stdout the converted content."""
    text = sys.stdin.buffer.read().decode("utf-8", errors="surrogateescape")
    if mode == "clean":
        text = REPO_RE.sub(lambda m: CANONICAL_V02, text)
        text = VITIS_RE.sub(lambda m: CANONICAL_VITIS, text)
    else:
        text = text.replace(CANONICAL_V02, V02)
        if vitis_root:
            text = text.replace(CANONICAL_VITIS, vitis_root)
    sys.stdout.buffer.write(text.encode("utf-8", errors="surrogateescape"))


def build():
    import vitis  # only available inside `vitis -s`

    client = vitis.create_client()
    try:
        if os.path.isfile(os.path.join(WS, "_ide", ".wsdata", "version.ini")):
            client.set_workspace(path=WS)
        else:
            # Vitis's workspace marker (_ide/.wsdata/version.ini) is gitignored,
            # so a fresh clone has to be initialized as a workspace.
            client.update_workspace(path=WS)
        plat = client.get_component(name=PLATFORM)
        for d in DOMAINS:
            print(f"\n== Regenerating BSP sources: {d}")
            plat.get_domain(name=d).regenerate()
        print(f"\n== Building {PLATFORM} (BSPs + FSBL)")
        plat.build()
        print(f"\n== Building {APP}")
        client.get_component(name=APP).build()
    finally:
        vitis.dispose()


def verify():
    expected = [
        os.path.join(WS, PLATFORM, "export", PLATFORM, "sw", "boot", "fsbl.elf"),
        os.path.join(WS, APP, "build", APP + ".elf"),
    ]
    missing = [p for p in expected if not os.path.isfile(p)]
    print()
    for p in expected:
        print(("  OK       " if p not in missing else "  MISSING  ") + os.path.relpath(p, WS))
    if missing:
        sys.exit("Setup failed: see the build output above.")
    print(f"\nDone. Open the workspace with:  vitis -w {WS}")


if __name__ == "__main__":
    # git runs these two modes with plain python3; see configure_git_filter().
    if len(sys.argv) > 1 and sys.argv[1] == "--git-clean":
        git_filter("clean")
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--git-smudge":
        git_filter("smudge", sys.argv[2] if len(sys.argv) > 2 else None)
        sys.exit(0)

    vitis_root = check_vitis()
    print(f"Workspace: {WS}\nVitis:     {vitis_root}\n")
    relocate_paths(vitis_root)
    remove_stale_build_dirs()
    configure_git_filter(vitis_root)
    build()
    if in_git_clone():
        refresh_git_index()  # the build rewrites some of these files
    verify()
