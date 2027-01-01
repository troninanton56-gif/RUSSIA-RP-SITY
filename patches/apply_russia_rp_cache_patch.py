#!/usr/bin/env python3
from pathlib import Path
import shutil
import sys

repo = Path(__file__).resolve().parents[1]
source_root = Path(sys.argv[1]).resolve()

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"{label}: expected one match, found {count}")
    return source.replace(old, new, 1)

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

boot_target = source_root / "app/src/main/java/com/multirium/mobile/core/BootDiagnostics.java"
boot_target.parent.mkdir(parents=True, exist_ok=True)
boot_diagnostics_source = r'''package com.multirium.mobile.core;

import android.content.Context;
import android.os.Build;
import android.os.Process;
import android.system.Os;
import android.util.Log;

import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/** Captures launcher/game startup milestones before a native client crash. */
public final class BootDiagnostics {
    private static File log;
    private static boolean installed;

    private BootDiagnostics() {}

    public static synchronized void install(Context context) {
        if (installed) return;
        try {
            Context app = context.getApplicationContext();
            File dir = app.getExternalFilesDir(null);
            if (dir == null) dir = app.getFilesDir();
            if (!dir.exists() && !dir.mkdirs()) {
                throw new IllegalStateException("Cannot create diagnostics directory");
            }

            log = new File(dir, "boot_log.txt");
            try (FileOutputStream stream = new FileOutputStream(log, false)) {
                String arch = Process.is64Bit() ? "64-bit" : "32-bit";
                String header = "=== RUSSIA RP startup diagnostics ===\n"
                        + "time=" + System.currentTimeMillis() + "\n"
                        + "pid=" + Process.myPid() + "\n"
                        + "arch=" + arch + "\n"
                        + "device=" + Build.MANUFACTURER + " " + Build.MODEL + "\n"
                        + "android=" + Build.VERSION.RELEASE + " (SDK " + Build.VERSION.SDK_INT + ")\n"
                        + "abis=" + Arrays.toString(Build.SUPPORTED_ABIS) + "\n";
                stream.write(header.getBytes(StandardCharsets.UTF_8));
            }

            try {
                Os.setenv("AXIOM_BOOT_LOG", log.getAbsolutePath(), true);
            } catch (Exception e) {
                Log.w("AXIOM_BOOT", "Could not publish native log path", e);
            }

            final Thread.UncaughtExceptionHandler previous =
                    Thread.getDefaultUncaughtExceptionHandler();
            Thread.setDefaultUncaughtExceptionHandler((thread, error) -> {
                mark("Java fatal on " + thread.getName() + ": " + Log.getStackTraceString(error));
                if (previous != null) {
                    previous.uncaughtException(thread, error);
                } else {
                    Process.killProcess(Process.myPid());
                    System.exit(10);
                }
            });

            installed = true;
            mark("Diagnostics installed");
        } catch (Exception e) {
            Log.e("AXIOM_BOOT", "Cannot initialize startup diagnostics", e);
        }
    }

    public static synchronized void mark(String message) {
        if (log == null) return;
        try {
            if (log.length() > 524288) {
                try (FileOutputStream truncate = new FileOutputStream(log, false)) {
                    truncate.write("=== diagnostics log rotated ===\n".getBytes(StandardCharsets.UTF_8));
                }
            }
            Log.i("AXIOM_BOOT", message);
            try (FileOutputStream stream = new FileOutputStream(log, true)) {
                stream.write(("[boot] " + message + "\n").getBytes(StandardCharsets.UTF_8));
            }
        } catch (Exception e) {
            Log.e("AXIOM_BOOT", "Cannot write startup diagnostics", e);
        }
    }
}'''
boot_target.write_text(boot_diagnostics_source, encoding="utf-8", newline="\n")

# Avoid the GTA SCM put_object_at opcode during network-object creation.
# The crash report shows CRunningScript::ProcessCommands200To299 followed by
# CEntity::GetDistanceFromCentreOfMassToBaseOfModel immediately after object
# creation. create_object already receives the final coordinates, so the extra
# put_object_at command is redundant and can dereference an invalid entity.
object_file = source_root / "app/src/main/cpp/multirium/game/net/ObjectMP.cpp"
object_text = object_file.read_text(encoding="utf-8")
old_object_include = '#include "game/modelinfo/ModelInfo.h"'
new_object_include = old_object_include + '\n#include "game/core/Streaming.h"'
if object_text.count(old_object_include) != 1:
    raise SystemExit("ObjectMP.cpp model-info include was not found exactly once")
object_text = object_text.replace(old_object_include, new_object_include, 1)
old_model_guard = """    if(!CModelInfo::GetModelInfo(iModel))
        iModel = 18631;

    m_bAttachedType = 0;"""
new_model_guard = """    if(!CModelInfo::GetModelInfo(iModel))
        iModel = 18631;

    // create_object queries model bounds/collision data inside the GTA SCM
    // interpreter. Never execute it while the network object's model is absent.
    if (iModel <= 0 || iModel >= CModelInfo::NUM_MODEL_INFOS ||
        !CStreaming::IsModelSafeToLoad(iModel) ||
        !CStreaming::TryLoadModel(iModel)) {
        Log("[NETOBJ] model load failed model=%d", iModel);
        return;
    }

    m_bAttachedType = 0;"""
if object_text.count(old_model_guard) != 1:
    raise SystemExit("ObjectMP.cpp model guard anchor was not found exactly once")
object_text = object_text.replace(old_model_guard, new_model_guard, 1)
old_object_init = """    ScriptCommand(&create_object, iModel, vecPos.x, vecPos.y, vecPos.z, &m_dwGTAId);
    if(!m_dwGTAId) return;

    ScriptCommand(&put_object_at, m_dwGTAId, vecPos.x, vecPos.y, vecPos.z);

    m_pEntity = GamePool_Object_GetAt(m_dwGTAId);

    if(!m_pEntity) return;
"""
new_object_init = """    ScriptCommand(&create_object, iModel, vecPos.x, vecPos.y, vecPos.z, &m_dwGTAId);
    if(!m_dwGTAId) return;

    // create_object already spawns at vecPos; do not call put_object_at.
    // That SCM opcode crashes in ProcessCommands200To299 on invalid entities.
    m_pEntity = GamePool_Object_GetAt(m_dwGTAId);
    if(!m_pEntity) {
        ScriptCommand(&destroy_object, m_dwGTAId);
        m_dwGTAId = 0;
        return;
    }
    m_pEntity->SetPosn(vecPos.x, vecPos.y, vecPos.z);
"""
object_text = replace_once(object_text, old_object_init, new_object_init,
                           "Guard network object creation against invalid SCM placement")
object_file.write_text(object_text, encoding="utf-8", newline="\n")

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


# Avoid the SCM rotation opcode for streamed network objects. The crash report
# enters ProcessCommands200To299 while the object pool is being initialized.
rotation_file = source_root / "app/src/main/cpp/multirium/game/net/ObjectMP.cpp"
rotation_text = rotation_file.read_text(encoding="utf-8")
old_rotation = """void CObject::InstantRotate(float x, float y, float z)
{
    if (m_pEntity)
    {
        ScriptCommand(&set_object_rotation, m_dwGTAId, x, y, z);
    }
}"""
new_rotation = """void CObject::InstantRotate(float x, float y, float z)
{
    // Avoid the unsafe SCM set_object_rotation call during network streaming.
    // Rotation is temporarily deferred; position and object creation remain active.
    if (!m_pEntity) return;
    Log("[NETOBJ] SCM rotation skipped id=%u", m_dwGTAId);
}"""
if rotation_text.count(old_rotation) != 1:
    raise SystemExit("ObjectMP.cpp InstantRotate SCM block was not found exactly once")
rotation_file.write_text(rotation_text.replace(old_rotation, new_rotation, 1),
                         encoding="utf-8", newline="\\n")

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

# Make the crash-report button export both startup and native client logs.
send_log_start = text.index("    public final void sendLogFile() {")
send_log_end = text.index("\n    private void toast(", send_log_start)
new_send_log = r'''    public final void sendLogFile() {
        Context context = requireContext().getApplicationContext();
        File root = context.getExternalFilesDir(null);
        if (root == null) root = context.getFilesDir();
        File report = new File(root, "russia-rp-crash-report.txt");

        try (java.io.FileOutputStream output = new java.io.FileOutputStream(report, false)) {
            String header = "RUSSIA RP crash report\n"
                    + "Device: " + android.os.Build.MANUFACTURER + " " + android.os.Build.MODEL + "\n"
                    + "Android: " + android.os.Build.VERSION.RELEASE + " (SDK " + android.os.Build.VERSION.SDK_INT + ")\n"
                    + "ABIs: " + java.util.Arrays.toString(android.os.Build.SUPPORTED_ABIS) + "\n"
                    + "Report time: " + System.currentTimeMillis() + "\n";
            output.write(header.getBytes(java.nio.charset.StandardCharsets.UTF_8));

            String[] names = {"boot_log.txt", "samp_log.txt"};
            for (String name : names) {
                output.write(("\n===== " + name + " =====\n").getBytes(java.nio.charset.StandardCharsets.UTF_8));
                File source = new File(root, name);
                if (!source.isFile() || source.length() == 0) {
                    output.write("File not found or empty\n".getBytes(java.nio.charset.StandardCharsets.UTF_8));
                    continue;
                }
                try (java.io.FileInputStream input = new java.io.FileInputStream(source)) {
                    byte[] buffer = new byte[8192];
                    int count;
                    long copied = 0;
                    while ((count = input.read(buffer)) != -1 && copied < 4194304L) {
                        int allowed = (int) Math.min((long) count, 4194304L - copied);
                        output.write(buffer, 0, allowed);
                        copied += allowed;
                        if (allowed < count) break;
                    }
                    if (source.length() > copied) {
                        output.write("\n[log truncated at 4 MiB]\n".getBytes(java.nio.charset.StandardCharsets.UTF_8));
                    }
                }
            }
        } catch (Exception e) {
            Toast.makeText(requireContext(), "Не удалось создать отчёт: " + e.getMessage(), Toast.LENGTH_LONG).show();
            return;
        }

        Uri uriForFile = FileProvider.getUriForFile(
                context, context.getPackageName() + ".provider", report);
        Intent intent = new Intent(Intent.ACTION_SEND);
        intent.setType("text/plain");
        intent.putExtra(Intent.EXTRA_STREAM, uriForFile);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        startActivity(Intent.createChooser(intent, "Отправить отчёт о вылете"));
    }'''
text = text[:send_log_start] + new_send_log + text[send_log_end:]
text = replace_once(text,
    '    public final void startGame() {\n        com.multirium.mobile.core.BootDiagnostics.mark("Play pressed; launching Samp");',
    '    public final void startGame() {\n        com.multirium.mobile.core.BootDiagnostics.install(requireContext().getApplicationContext());\n        com.multirium.mobile.core.BootDiagnostics.mark("Play pressed; launching Samp");',
    "Install diagnostics before game start")

# Expose report export directly on the launcher home screen.
play_listener = '''        getBinding().launcherMainPlayBtn.setOnClickListener(v -> {
            getBinding().loader.setVisibility(View.VISIBLE);
            getBinding().loader.startAnimation(fadeIn);
            startGameTimer();
        });'''
report_listener = play_listener + '''

        android.widget.Button crashReportButton = new android.widget.Button(requireContext());
        crashReportButton.setText("Отчёт о вылете");
        crashReportButton.setTextSize(13);
        crashReportButton.setAllCaps(false);
        crashReportButton.setTextColor(android.graphics.Color.WHITE);
        android.graphics.drawable.GradientDrawable reportBackground = new android.graphics.drawable.GradientDrawable();
        reportBackground.setColor(android.graphics.Color.rgb(35, 43, 55));
        reportBackground.setCornerRadius(18 * getResources().getDisplayMetrics().density);
        crashReportButton.setBackground(reportBackground);
        crashReportButton.setOnClickListener(v -> sendLogFile());
        crashReportButton.setContentDescription("Создать и отправить отчёт о вылете игры");
        android.widget.FrameLayout.LayoutParams reportParams = new android.widget.FrameLayout.LayoutParams(
                android.view.ViewGroup.LayoutParams.WRAP_CONTENT,
                (int) (48 * getResources().getDisplayMetrics().density),
                android.view.Gravity.BOTTOM | android.view.Gravity.END);
        int reportMargin = (int) (14 * getResources().getDisplayMetrics().density);
        reportParams.setMargins(reportMargin, reportMargin, reportMargin, reportMargin);
        getBinding().getRoot().addView(crashReportButton, reportParams);'''
text = replace_once(text, play_listener, report_listener, "Launcher crash-report button")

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

# Add lifecycle milestones to the native game Activity.
samp_file = source_root / "app/src/main/java/com/multirium/mobile/core/Samp.java"
samp_text = samp_file.read_text(encoding="utf-8")
samp_text = replace_once(samp_text,
    '    public void onCreate(Bundle savedInstanceState) {\n        Log.i(TAG, "**** onCreate");',
    '    public void onCreate(Bundle savedInstanceState) {\n        BootDiagnostics.install(getApplicationContext());\n        BootDiagnostics.mark("Samp.onCreate begin");\n        Log.i(TAG, "**** onCreate");',
    "Samp onCreate marker")
samp_text = replace_once(samp_text,
    '        super.onCreate(savedInstanceState);\n        instance = this;',
    '        super.onCreate(savedInstanceState);\n        BootDiagnostics.mark("Samp super.onCreate complete");\n        instance = this;',
    "Samp super marker")
samp_text = replace_once(samp_text,
    '        try {\n            initializeSAMP();\n        } catch (UnsatisfiedLinkError e5) {\n            Log.e(TAG, e5.getMessage());\n        }',
    '        BootDiagnostics.mark("initializeSAMP begin");\n        try {\n            initializeSAMP();\n            BootDiagnostics.mark("initializeSAMP returned");\n        } catch (UnsatisfiedLinkError e5) {\n            BootDiagnostics.mark("initializeSAMP UnsatisfiedLinkError: " + Log.getStackTraceString(e5));\n            Log.e(TAG, e5.getMessage());\n        }',
    "Samp native init markers")
samp_text = replace_once(samp_text,
    '    public void exitGame() {\n        // JNI can call this from the engine thread. Keep Activity operations on UI.',
    '    public void exitGame() {\n        BootDiagnostics.mark("exitGame requested by native client");\n        // JNI can call this from the engine thread. Keep Activity operations on UI.',
    "Samp exit marker")
samp_text = replace_once(samp_text,
    '    public void onDestroy() {\n        // Also handle a task removed from Recents or an actual Activity destruction.',
    '    public void onDestroy() {\n        BootDiagnostics.mark("Samp.onDestroy invoked");\n        // Also handle a task removed from Recents or an actual Activity destruction.',
    "Samp destroy marker")
samp_file.write_text(samp_text, encoding="utf-8", newline="\n")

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
    cmake_file.write_text(cmake_text, encoding="utf-8", newline="\n")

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
