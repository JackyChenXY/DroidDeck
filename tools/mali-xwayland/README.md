# Mali Xwayland redraw test build

This branch contains the DroidDeck sources and the private graphics runtime used to test X11 redraws on a Redmi K Pad. The Android package ID of the downloadable test APK is `com.droiddeck.launcher.kpadtest`. It can be installed alongside DroidDeck and uses separate application data.

## Testing on another Mali device

Use the OpenGL KDE desktop with a PanVK Linux driver and Mali bridge enabled. In **Settings → Overview → Details → Xwayland redraw fix**, compare **Automatic** with **On**. Fully exit and reopen KDE between runs. Automatic selects the private PanVK Xwayland on the verified K Pad configuration. On another device it provides the baseline. **Off** disables the redraw fix even on the K Pad.

The route requires a working per-executable Mali bridge, a Mali render-node stand-in, Ubuntu `xwayland 2:24.1.10-1` and `libgl1-mesa-dri:arm64 26.0.8-*`. The session keeps its existing route when a prerequisite fails. With the fix active, KWin uses MaliBridge, Xwayland uses PanVK with DRI3, and applications retain their usual PanVK driver. The desktop log records which Xwayland actually starts.

Close existing instances, then use `chromium --ozone-platform=x11` and `SAL_USE_VCLPLUGIN=gen libreoffice --calc` in separate KDE terminals. Scroll or repaint Chromium, switch between the applications, then minimize and restore both. In a KDE terminal, `grep -i xwayland "$DD_DEBUG_DIR/desktop.log"` shows the server selection. Share the device model, GPU, PanVK version and results for each setting.

## Source and binary provenance

The source base is DroidDeck commit `fd3e898d31856b3dd1aafc15080d719ea46e4226` from upstream PR #3939. This snapshot also carries the earlier Mali desktop launcher and Xwayland integration used by the tested APK. The eight arm64 ELFs in `runtime/` come from that APK. The normal Gradle session-asset staging step copies them to the paths listed in `SHA256SUMS`. To check them from this directory, run `(cd runtime && sha256sum -c ../SHA256SUMS)`.

The Zink changes preserve the imported dma-buf modifier and include DroidDeck's sampler-view rebind change. The Xwayland patch synchronizes supported server-owned, single-plane linear RGB buffers at the handoff to KWin, after glamor's flush and before the Wayland surface commit. The patch retains the existing DRI3 and Present paths. The matching license notices are in `app/src/main/assets/licenses/mesa-26.0.8-dri3.zip` and `xwayland-panvk.zip`.

## Building the native components

Use an amd64 Linux build environment with the AArch64 GNU cross toolchain and the arm64 Mesa/Xwayland development dependencies. The checked-in patches apply to these source archives.

| Archive | SHA-256 |
| --- | --- |
| [Mesa 26.0.8](https://archive.mesa3d.org/mesa-26.0.8.tar.xz) | `caf1c0061a68e88dfa74967a7e780c0e85d65b6c4e334cd69095a5dc54ad78bc` |
| [Xwayland 24.1.10](https://archive.ubuntu.com/ubuntu/pool/main/x/xwayland/xwayland_24.1.10.orig.tar.xz) | `459762be8ea046c94386687d77a87add6073868bee14f02913eafebb945b7aa0` |

Set `repo` to this DroidDeck checkout. From the directory containing the extracted upstream sources, run the following commands.

```sh
candidate="$repo/tools/mali-xwayland"
mesa=/usr/local/lib/droiddeck-x11-mesa-26.0.8
patch -d mesa-26.0.8 -p1 < "$candidate/mesa-26.0.8.patch"
patch -d xwayland-24.1.10 -p1 < "$candidate/xwayland-24.1.10.patch"
meson setup build-mesa mesa-26.0.8 --cross-file "$candidate/arm64.ini" \
  --buildtype=release --prefix=/usr --libdir=lib/aarch64-linux-gnu -Db_ndebug=true -Db_lto=false \
  -Dgallium-drivers=zink -Dvulkan-drivers= -Dplatforms=x11,wayland -Dglx=dri -Degl=enabled \
  -Dgbm=enabled -Dllvm=disabled -Dgallium-va=disabled -Dglvnd=enabled -Dbuild-tests=false \
  -Dvalgrind=disabled -Dlibunwind=disabled -Dvideo-codecs= \
  -Ddri-drivers-path="$mesa/dri" -Dgbm-backends-path="$mesa/gbm"
ninja -C build-mesa
DESTDIR="$PWD/staged-mesa" ninja -C build-mesa install
aarch64-linux-gnu-gcc -O2 -shared -fPIC "$repo/tools/linuxfs/desktop/mesa-server-env.c" -o libdroiddeck-server-env.so
meson setup build-xwayland xwayland-24.1.10 --cross-file "$candidate/arm64.ini" \
  --prefix=/usr --buildtype=release -Dglamor=true -Dglx=true -Ddri3=true -Dxwayland_ei=portal \
  -Dxkb_bin_dir=/usr/bin -Dxkb_dir=/usr/share/X11/xkb -Dxvfb=false -Ddocs=false -Ddevel-docs=false
ninja -C build-xwayland hw/xwayland/Xwayland
aarch64-linux-gnu-strip -o Xwayland build-xwayland/hw/xwayland/Xwayland
```

The Mesa payload uses the four installed shared libraries, the Zink DRI module, the GBM DRI backend and the server environment helper. The published copies were stripped with `aarch64-linux-gnu-strip --strip-unneeded`. After preparing DroidDeck's standard runtime inputs, use `./gradlew --init-script tools/mali-xwayland/qa.gradle :app:assembleRelease` for the separate Android test package ID. The distributed APK carries a local test signature.
