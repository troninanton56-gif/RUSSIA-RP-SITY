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

# Pin the launcher server list to the requested Piter endpoint.
activity_file = source_root / "app/src/main/java/com/multirium/mobile/launcher/MainActivity.kt"
activity_text = activity_file.read_text(encoding="utf-8")
start = activity_text.index("        val scall = sInterface.servers")
end = activity_text.index("        val ncall = sInterface.news", start)
server_block = """        // RUSSIA RP primary server: Piter.
        val piterServer = ServerInfoResponse(
            1, "178.130.53.117", "1609", "Питер",
            0, 0, true, "Основной сервер RUSSIA RP"
        ).apply {
            region = "ПИТЕР"
            serverColor = "#42C7F3"
        }
        Lists.slist.clear()
        Lists.slist.add(piterServer)
        ServerSelectionStore.save(this, piterServer)
        serversLoading = false
        serversLoadFailed = false

"""
activity_text = activity_text[:start] + server_block + activity_text[end:]
activity_file.write_text(activity_text, encoding="utf-8", newline="\n")

# The native engine previously ignored the selected-server preference and connected
# to a hard-coded legacy endpoint. Point the actual RakNet connection at Piter.
native_main = source_root / "app/src/main/cpp/multirium/main.cpp"
native_text = native_main.read_text(encoding="utf-8")
old_endpoint = 'new CNetGame(OBFUSCATE("5.182.4.101"), 4745,'
new_endpoint = 'new CNetGame(OBFUSCATE("178.130.53.117"), 1609,'
if native_text.count(old_endpoint) != 1:
    raise SystemExit("Expected legacy CNetGame endpoint was not found exactly once")
native_main.write_text(native_text.replace(old_endpoint, new_endpoint, 1), encoding="utf-8", newline="\n")

netgame_file = source_root / "app/src/main/cpp/multirium/net/netgame.cpp"
netgame_text = netgame_file.read_text(encoding="utf-8")
netgame_text = netgame_text.replace('strcpy(m_szHostName, "LIVE RUSSIA");',
                                    'strcpy(m_szHostName, "Piter");', 1)
netgame_text = netgame_text.replace('AddDebugMessage("Connect to LIVE RUSSIA");',
                                    'AddDebugMessage("Connect to Piter");', 1)
netgame_file.write_text(netgame_text, encoding="utf-8", newline="\n")

settings_file = source_root / "app/src/main/assets/settings.ini"
if settings_file.is_file():
    settings_text = settings_file.read_text(encoding="utf-8")
    settings_text = settings_text.replace("host = ", "host = 178.130.53.117", 1)
    settings_text = settings_text.replace("port = ", "port = 1609", 1)
    settings_file.write_text(settings_text, encoding="utf-8", newline="\n")

selected_file = source_root / "app/src/main/java/com/multirium/mobile/launcher/util/SelectedGameServer.java"
selected_text = selected_file.read_text(encoding="utf-8")
selected_text = selected_text.replace('name.isEmpty() ? "AXIOM" : name',
                                      'name.isEmpty() ? "Питер" : name', 1)
selected_file.write_text(selected_text, encoding="utf-8", newline="\n")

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
text = text.replace('"RUSSIA RP | #1"', '"Питер"')
old_server_info = """        } else {
            getBinding().launcherMainCurrentServerProgress.setVisibility(View.VISIBLE);
            getBinding().launcherMainCurrentServerOnlineInfo.setText("ОНЛАЙН СЕРВЕРА: " + onlinePlayers + " из " + maxPlayers);
            getBinding().launcherMainCurrentServerOnlineInfo.setVisibility(View.VISIBLE);
        }"""
new_server_info = """        } else {
            getBinding().launcherMainCurrentServerProgress.setVisibility(View.GONE);
            String ip = prefs.getString("ip", "178.130.53.117");
            String port = prefs.getString("port", "1609");
            getBinding().launcherMainCurrentServerOnlineInfo.setText("АДРЕС: " + ip + ":" + port);
            getBinding().launcherMainCurrentServerOnlineInfo.setVisibility(View.VISIBLE);
        }"""
if text.count(old_server_info) != 1:
    raise SystemExit("MainFragment server address display block was not found exactly once")
text = text.replace(old_server_info, new_server_info, 1)
main_file.write_text(text, encoding="utf-8", newline="\n")

# The Android project has CMake sources, but the original Gradle configuration only
# packaged prebuilt jniLibs. Build configuration is handled by the workflow; make the
# CMake project portable when the bundled GlossHook archive is supplied as a shared lib.
cmake_file = source_root / "app/src/main/cpp/multirium/CMakeLists.txt"
if cmake_file.is_file():
    cmake_text = cmake_file.read_text(encoding="utf-8")
    old_glosshook = """set(glosshook-path "${CMAKE_CURRENT_SOURCE_DIR}/vendor/GlossHook/lib/${ANDROID_ABI}/libGlossHook.a")
add_library(glosshook STATIC IMPORTED)
set_target_properties(glosshook PROPERTIES IMPORTED_LOCATION ${glosshook-path})"""
    new_glosshook = """set(glosshook-static-path "${CMAKE_CURRENT_SOURCE_DIR}/vendor/GlossHook/lib/${ANDROID_ABI}/libGlossHook.a")
set(glosshook-shared-path "${CMAKE_CURRENT_SOURCE_DIR}/vendor/GlossHook/lib/${ANDROID_ABI}/libGlossHook.so")
if(EXISTS ${glosshook-static-path})
    add_library(glosshook STATIC IMPORTED)
    set_target_properties(glosshook PROPERTIES IMPORTED_LOCATION ${glosshook-static-path})
elseif(EXISTS ${glosshook-shared-path})
    add_library(glosshook SHARED IMPORTED)
    set_target_properties(glosshook PROPERTIES IMPORTED_LOCATION ${glosshook-shared-path})
else()
    message(FATAL_ERROR "GlossHook library is missing for ${ANDROID_ABI}")
endif()"""
    if old_glosshook in cmake_text:
        cmake_text = cmake_text.replace(old_glosshook, new_glosshook, 1)
    elif "set(glosshook-static-path" not in cmake_text:
        raise SystemExit("Could not locate GlossHook CMake import block")
    cmake_file.write_text(cmake_text, encoding="utf-8", newline="\\n")

    for abi in ("arm64-v8a", "armeabi-v7a"):
        vendor_dir = source_root / "app/src/main/cpp/multirium/vendor/GlossHook/lib" / abi
        static_lib = vendor_dir / "libGlossHook.a"
        shared_lib = vendor_dir / "libGlossHook.so"
        if not static_lib.is_file():
            if not shared_lib.is_file():
                raise SystemExit("GlossHook library is missing for " + abi)
            jni_dir = source_root / "app/src/main/jniLibs" / abi
            jni_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(shared_lib, jni_dir / "libGlossHook.so")

# The native cache root is getExternalFilesDir(null). The cache ZIP wraps every asset
# in one top-level "files/" directory; DownloadFilesFragment strips that wrapper and
# installs models/, Textures/, audio/, etc. directly under this storage root.
print("Installed RUSSIA RP downloader:", downloader_target)
print("Installed detailed cache progress layout:", layout_target)
print("Configured Piter server 178.130.53.117:1609 in launcher and native RakNet client.")
print("Updated MainFragment to prepare SAMP/settings.ini before checking install state.")
