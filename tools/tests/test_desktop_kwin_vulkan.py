import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import unittest


TOOLS = Path(__file__).resolve().parents[1]
DESKTOP = (TOOLS / "linuxfs/desktop/droiddeck-desktop").read_text()
HELPER = (TOOLS / "linuxfs/overlay/usr/local/bin/droiddeck-kwin-vulkan").read_text()
BRIDGE = "/usr/local/share/vkbridge/droidbridge_icd.json"


class KWinVulkanTest(unittest.TestCase):
    def run_desktop(self, bridge="1", first="MESA_PANVK", profiled="ARM_PROPRIETARY",
                    socket_case="new", previous_profile=False, *, standin=False,
                    redraw="auto", kpad=False, gpu="Mali-G925-Immortalis MC12",
                    build="PanVK-kbase (git-5a07217f03)", version="2:24.1.10-1",
                    bundled_server=True, private_mesa=True):
        with tempfile.TemporaryDirectory() as folder, socket.socket(socket.AF_UNIX) as server:
            root = Path(folder)
            socket_path = root / "vkbridge.sock"
            endpoint = socket_path if socket_case == "standard" else root / "server.sock"
            server.bind(str(endpoint))
            conf = root / "droiddeck-kwin-vulkan/vulkan/loader_settings.d/vk_loader_settings.json"
            if socket_case == "occupied":
                socket_path.write_text("existing endpoint")
            if socket_case == "linked":
                socket_path.symlink_to(endpoint)
            if previous_profile:
                conf.parent.mkdir(parents=True)
                conf.write_text("previous profile")
            client = root / "selected driver.json"
            client.touch()
            stub = root / "vulkaninfo"
            stub.write_text("""#!/bin/sh
test "$VK_DRIVER_FILES" = "$DD_VKBRIDGE_FALLBACK_ICD" || exit 1
test "$VK_ICD_FILENAMES" = "$VK_DRIVER_FILES" || exit 1
if test -n "${VKBRIDGE_SOCKET:-}"; then id=$FIRST; else
  test -S "$XDG_RUNTIME_DIR/vkbridge.sock" || exit 1
  grep -Fq '"app_keys":["/usr/bin/vulkaninfo"]' "${XDG_CONFIG_DIRS%%:*}/vulkan/loader_settings.d/vk_loader_settings.json" || exit 1
  id=$PROFILED
fi
printf 'driverID = DRIVER_ID_%s\\n' "$id"
printf 'deviceName = %s\\ndriverInfo = %s\\n' "$GPU_NAME" "$DRIVER_BUILD"
if test "$id" = MIXED; then printf 'driverID = DRIVER_ID_ARM_PROPRIETARY\\n'; fi
""")
            stub.chmod(0o755)
            helper = root / "helper"
            bundled = root / "Xwayland"
            if bundled_server:
                bundled.touch(mode=0o755)
            helper.write_text(HELPER.replace("/usr/bin/vulkaninfo --summary", f'"{stub}" --summary')
                              .replace("/usr/local/libexec/droiddeck-panvk-x11/Xwayland", str(bundled))
                              .replace("dpkg-query -W -f='${Version}' xwayland", 'echo "$XWL_VERSION"')
                              .replace("/usr/local/bin/droiddeck-kwin-mesa --available",
                                       "true" if private_mesa else "false"))
            helper.chmod(0o755)
            start = DESKTOP.index("  mkdir -p /run/droiddeck/kwin")
            end = DESKTOP.index("\nfi", start)
            block = DESKTOP[start:end].replace("/run/droiddeck/kwin", str(root / "bin")).replace(
                "/usr/local/bin/droiddeck-kwin-vulkan", str(helper))
            script = block + '\nprintf "%s\\n" "$VK_DRIVER_FILES" "${VKBRIDGE_SOCKET:-unset}"'
            env = dict(os.environ, XDG_RUNTIME_DIR=folder, DD_VKBRIDGE=bridge,
                       VK_DRIVER_FILES=BRIDGE, VKBRIDGE_SOCKET=str(endpoint),
                       DD_VKBRIDGE_FALLBACK_ICD=str(client), FIRST=first, PROFILED=profiled,
                       DD_MALI_RENDER_STANDIN=str(int(standin)), DD_XWAYLAND_REDRAW=redraw,
                       DD_XWAYLAND_KPAD=str(int(kpad)), GPU_NAME=gpu, DRIVER_BUILD=build, XWL_VERSION=version)
            result = subprocess.run(["bash", "-eu", "-c", script], env=env,
                                    text=True, capture_output=True, check=True, timeout=10)
            route, sock = result.stdout.splitlines()[-2:]
            wrapper = (root / "bin/kwin_wayland").read_text()
            if route == str(client):
                self.assertIn("droiddeck-kwin-vulkan", wrapper)
                settings = json.loads(conf.read_text())["settings"]
                both = "DD_KWIN_MESA_DRI3=1" in wrapper
                keys = ["/usr/bin/kwin_wayland", "/usr/bin/Xwayland"] if both else ["/usr/bin/kwin_wayland"]
                self.assertEqual(settings["app_keys"], keys)
                self.assertTrue(settings["additional_drivers_use_exclusively"])
                self.assertEqual(settings["additional_drivers"], [{"path": BRIDGE}])
                self.assertEqual(sock, "unset")
                if both:
                    return "panvk" if "DD_KWIN_PANVK_XWAYLAND=1" in wrapper else "bridge"
                return "split"
            self.assertNotIn("XDG_CONFIG_DIRS", wrapper)
            self.assertEqual((route, sock), (BRIDGE, str(endpoint)))
            if socket_case == "occupied":
                self.assertEqual(socket_path.read_text(), "existing endpoint")
            elif socket_case == "linked":
                self.assertEqual(socket_path.readlink(), endpoint)
            else:
                self.assertFalse(socket_path.is_symlink())
            if previous_profile:
                self.assertEqual(conf.read_text(), "previous profile")
            else:
                self.assertFalse(conf.exists())
            return "original"

    def test_kwin_profile_does_not_match_the_probe_or_children(self):
        self.assertEqual(self.run_desktop(), "split")

    def test_automatic_redraw_is_limited_to_the_tested_kpad_configuration(self):
        self.assertEqual(self.run_desktop(standin=True, kpad=True), "panvk")
        for changed in (dict(kpad=False), dict(gpu="Mali-G610"), dict(build="different PanVK build"),
                        dict(redraw="off")):
            with self.subTest(changed=changed):
                config = dict(standin=True, kpad=True)
                config.update(changed)
                self.assertEqual(self.run_desktop(**config), "bridge")

    def test_other_mali_devices_can_opt_in_and_restore_their_default(self):
        for gpu in ("Mali-G610", "Mali-G715-Immortalis", "Mali-G925-Immortalis MC12"):
            for redraw, expected in (("on", "panvk"), ("off", "bridge"), ("auto", "bridge"), ("other", "bridge")):
                with self.subTest(gpu=gpu, redraw=redraw):
                    self.assertEqual(self.run_desktop(standin=True, gpu=gpu, build="new PanVK build",
                                                      redraw=redraw), expected)

    def test_manual_selection_preserves_the_prerequisites(self):
        for changed, expected in ((dict(bridge="0"), "original"), (dict(first="MESA_RADV"), "original"),
                                  (dict(profiled="MESA_PANVK"), "original"), (dict(standin=False), "split"),
                                  (dict(private_mesa=False), "split"), (dict(version="2:24.1.10-2"), "bridge"),
                                  (dict(bundled_server=False), "bridge")):
            with self.subTest(changed=changed):
                config = dict(standin=True, redraw="on")
                config.update(changed)
                self.assertEqual(self.run_desktop(**config), expected)

    def test_disabled_bridge_or_other_client_driver_keeps_existing_route(self):
        self.assertEqual(self.run_desktop(bridge="0"), "original")
        self.assertEqual(self.run_desktop(first="MESA_RADV"), "original")

    def test_loader_ignoring_per_executable_settings_keeps_existing_route(self):
        self.assertEqual(self.run_desktop(profiled="MESA_PANVK"), "original")

    def test_loader_exposing_an_extra_driver_keeps_existing_route(self):
        self.assertEqual(self.run_desktop(profiled="MIXED"), "original")

    def test_bridge_listening_at_its_default_socket_is_usable(self):
        self.assertEqual(self.run_desktop(socket_case="standard"), "split")

    def test_foreign_endpoint_is_preserved(self):
        self.assertEqual(self.run_desktop(socket_case="occupied"), "original")

    def test_failed_probe_preserves_previous_profile_and_socket(self):
        self.assertEqual(self.run_desktop(profiled="MESA_PANVK", socket_case="linked", previous_profile=True), "original")
