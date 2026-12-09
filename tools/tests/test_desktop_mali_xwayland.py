import os
from pathlib import Path
import subprocess
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1]
DESKTOP = TOOLS / "linuxfs/desktop/kwin_wayland_wrapper"
HELPERS = TOOLS / "linuxfs/overlay/usr/local/bin"


class DesktopMaliXwaylandTest(unittest.TestCase):
    def test_only_the_affected_outer_desktop_adds_the_private_path(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "droiddeck-chromium-desktop").write_bytes((HELPERS / "droiddeck-chromium-desktop").read_bytes())
            runner = root / "wrapper"
            runner.write_text(DESKTOP.read_text().replace('exec /usr/bin/kwin_wayland_wrapper "$@"', 'printf "%s" "$PATH"'))
            env = {"PATH": "/usr/bin:/bin", "DD_DESKTOP": "1", "DD_MALI_RENDER_STANDIN": "1",
                   "GALLIUM_DRIVER": "zink", "XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0"}
            private = "/usr/local/libexec/droiddeck-kwin:"
            for delta, enabled in (({}, True), ({"DD_DESKTOP": "0"}, False), ({"DD_INSIDE": "1"}, False),
                                   ({"GALLIUM_DRIVER": "virgl"}, False), ({"DD_MALI_RENDER_STANDIN": "0"}, False),
                                   ({"WAYLAND_DISPLAY": ""}, False), ({"GAMESCOPE_WAYLAND_DISPLAY": "gs"}, False)):
                with self.subTest(delta=delta):
                    result = subprocess.check_output(["/bin/bash", str(runner)], env=env | delta, text=True)
                    self.assertEqual(result, (private if enabled else "") + env["PATH"])

    def test_only_kwin_rootless_xwayland_gets_shm_and_explicit_choices_win(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            server = root / "Xwayland"
            server.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n')
            server.chmod(0o755)
            readlink = root / "readlink"
            readlink.write_text('#!/bin/sh\nprintf "%s\\n" "$TEST_PARENT"\n')
            readlink.chmod(0o755)
            wrapper = root / "wrapper"
            wrapper.write_text((HELPERS / "droiddeck-xwayland").read_text().replace("/usr/bin/Xwayland", str(server)))
            for parent, args, override, add in (
                ("/usr/bin/kwin_wayland", [":1", "-rootless", "-wm", "4"], None, True),
                ("/data/test/linuxfs/usr/bin/kwin_wayland", ["-rootless"], None, True),
                ("/usr/bin/gamescope", ["-rootless"], None, False),
                ("/usr/bin/kwin_wayland", ["-version"], None, False),
                ("/usr/bin/kwin_wayland", ["-rootless", "-glamor", "es"], None, False),
                ("/usr/bin/kwin_wayland", ["-rootless", "-shm"], None, False),
                ("/usr/bin/kwin_wayland", ["-rootless"], "0", False),
                ("/usr/bin/kwin_wayland", ["-rootless"], "1", False),
            ):
                with self.subTest(parent=parent, args=args, override=override):
                    env = {"PATH": str(root) + os.pathsep + "/usr/bin:/bin", "TEST_PARENT": parent}
                    if override is not None:
                        env["XWAYLAND_NO_GLAMOR"] = override
                    got = subprocess.check_output(["/bin/sh", str(wrapper), *args], text=True, env=env).splitlines()
                    self.assertEqual(got, args + (["-shm"] if add else []))
