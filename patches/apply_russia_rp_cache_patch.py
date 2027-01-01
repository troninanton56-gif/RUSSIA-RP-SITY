#!/usr/bin/env python3
from pathlib import Path
import shutil
import sys

repo = Path(__file__).resolve().parents[1]
source_root = Path(sys.argv[1]).resolve()

downloader_source = repo / "patches" / "DownloadFilesFragment.java"
downloader_target = source_root / "app/src/main/java/com/multirium/mobile/launcher/fragments/DownloadFilesFragment.java"
if not downloader_source.is_file() or not downloader_target.is_file():
    raise SystemExit("DownloadFilesFragment.java source or target is missing")
shutil.copyfile(downloader_source, downloader_target)

layout_source = repo / "patches" / "launcher_download.xml"
layout_target = source_root / "app/src/main/res/layout/launcher_download.xml"
if not layout_source.is_file() or not layout_target.is_file():
    raise SystemExit("Launcher download layout source or target is missing")
shutil.copyfile(layout_source, layout_target)

main_file = source_root / "app/src/main/java/com/multirium/mobile/launcher/fragments/MainFragment.java"
text = main_file.read_text(encoding="utf-8")

play_check = "            if (Utils.isGameInstalled()) {"
if text.count(play_check) != 1:
    raise SystemExit("Could not uniquely locate MainFragment game-install check")
text = text.replace(
    play_check,
    "            // Create the AXIOM settings file after a valid new-cache install.\n"
    "            Utils.prepareClientSettings(requireContext());\n"
    + play_check,
    1,
)

old_guard = '''    public final void startLoadGameFiles() {
        if (Utils.hasNewCache(requireActivity().getExternalFilesDir(null))) {
            Toast.makeText(requireContext(), "Новый кеш обнаружен. Скачивание старого кеша отключено; проверьте настройки AXIOM.", Toast.LENGTH_LONG).show();
            return;
        }
'''
new_guard = '''    public final void startLoadGameFiles() {
        File storageRoot = requireActivity().getExternalFilesDir(null);
        Utils.prepareClientSettings(requireContext());
        if (Utils.hasNewCache(storageRoot)) {
            if (Utils.isGameInstalled()) {
                startGame();
                return;
            }
            Toast.makeText(requireContext(), "Новый кэш найден, но настройки игры не подготовлены. Перезапустите лаунчер.", Toast.LENGTH_LONG).show();
            return;
        }
'''
if text.count(old_guard) != 1:
    raise SystemExit("Could not uniquely locate MainFragment cache guard")
text = text.replace(old_guard, new_guard, 1)
main_file.write_text(text, encoding="utf-8", newline="\n")

# The native cache root is getExternalFilesDir(null). The cache ZIP wraps every asset
# in one top-level "files/" directory; DownloadFilesFragment strips that wrapper and
# installs models/, Textures/, audio/, etc. directly under this storage root.
print("Installed RUSSIA RP downloader:", downloader_target)
print("Installed detailed cache progress layout:", layout_target)
print("Updated MainFragment to prepare SAMP/settings.ini before checking install state.")
