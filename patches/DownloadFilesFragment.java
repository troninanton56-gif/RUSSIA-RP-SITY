package com.multirium.mobile.launcher.fragments;

import android.content.Context;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.LayoutInflater;
import android.view.View;
import android.view.ViewGroup;
import android.widget.Toast;

import androidx.annotation.NonNull;
import androidx.constraintlayout.widget.ConstraintLayout;
import androidx.fragment.app.Fragment;

import com.multirium.mobile.R;
import com.multirium.mobile.databinding.LauncherDownloadBinding;
import com.multirium.mobile.launcher.Utils;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

public class DownloadFilesFragment extends Fragment {
    private static final String DOWNLOAD_URL =
            "https://github.com/troninanton56-gif/RUSSIA-RP-SITY/releases/download/v1.0.0/files.zip";
    private static final String EXPECTED_SHA256 =
            "e4c479afb78f664c53c8d17f0e782f8c3f5733dbc97a710ecea24a1c8a6e1ccd";
    private static final long EXPECTED_ZIP_BYTES = 932534325L;
    private static final long EXPECTED_UNPACKED_BYTES = 1909102212L;
    private static final long FREE_SPACE_MARGIN = 128L * 1024L * 1024L;
    private static final int BUFFER_SIZE = 256 * 1024;
    private static final int MAX_DOWNLOAD_ATTEMPTS = 6;

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private LauncherDownloadBinding binding;

    @Override
    public View onCreateView(@NonNull LayoutInflater inflater, ViewGroup container,
                             Bundle savedInstanceState) {
        binding = LauncherDownloadBinding.inflate(inflater, container, false);
        ConstraintLayout root = binding.getRoot();
        binding.progressBar.setProgress(0);
        binding.loadingPercent.setText("0%");
        binding.loadingText.setText("Подготовка загрузки RUSSIA RP...");
        startDownload();
        return root;
    }

    private void startDownload() {
        final Context context = requireContext().getApplicationContext();
        final File base = context.getExternalFilesDir(null);
        if (base == null || (!base.isDirectory() && !base.mkdirs())) {
            showError("Не удалось открыть память приложения");
            return;
        }

        if (Utils.hasNewCache(base)) {
            Utils.prepareClientSettings(context);
            showInstalled();
            return;
        }

        final long requiredSpace = EXPECTED_ZIP_BYTES + EXPECTED_UNPACKED_BYTES + FREE_SPACE_MARGIN;
        if (base.getUsableSpace() < requiredSpace) {
            showError("Нужно освободить минимум 2,8 ГБ памяти и повторить загрузку");
            return;
        }

        final File zipFile = new File(base, ".russia-rp-cache.zip");
        final File partialFile = new File(base, ".russia-rp-cache.zip.part");
        final File stageDir = new File(base, ".russia-rp-cache-staging");
        final File backupDir = new File(base, ".russia-rp-cache-backup");

        Thread worker = new Thread(() -> {
            try {
                // Recover a previous interrupted installation before starting a new one.
                rollbackInstall(base, backupDir);
                deleteRecursively(stageDir);
                if (zipFile.exists() && !isValidArchive(zipFile) && !zipFile.delete()) {
                    throw new IOException("Не удалось удалить повреждённый архив");
                }

                if (!zipFile.isFile()) {
                    downloadArchive(partialFile);
                    if (!partialFile.renameTo(zipFile)) {
                        throw new IOException("Архив скачан, но не удалось завершить сохранение файла");
                    }
                }
                verifyArchive(zipFile);
                extractToStage(zipFile, stageDir);
                installStage(context, base, stageDir, backupDir);

                Utils.prepareClientSettings(context);
                if (!Utils.hasNewCache(base)) {
                    throw new IOException("Кэш распакован, но движок не видит models/imglist.dat");
                }
                File settings = new File(base, "SAMP/settings.ini");
                if (!settings.isFile()) {
                    throw new IOException("Не удалось создать SAMP/settings.ini");
                }

                deleteRecursively(backupDir);
                deleteRecursively(stageDir);
                if (zipFile.exists()) zipFile.delete();
                if (partialFile.exists()) partialFile.delete();
                postUi(this::showInstalled);
            } catch (Exception error) {
                deleteRecursively(stageDir);
                rollbackInstall(base, backupDir);
                // Keep the partial ZIP so the next attempt can resume with an HTTP Range request.
                final String message = safeMessage(error)
                        + (partialFile.isFile() && partialFile.length() > 0
                        ? "\nЧасть архива сохранена — следующая попытка продолжит загрузку." : "");
                postUi(() -> showError(message));
            }
        }, "RUSSIA-RP-cache-installer");
        worker.start();
    }

    private void downloadArchive(File partFile) throws Exception {
        final long phaseStartedAt = android.os.SystemClock.elapsedRealtime();
        IOException lastFailure = null;

        for (int attempt = 1; attempt <= MAX_DOWNLOAD_ATTEMPTS; attempt++) {
            HttpURLConnection connection = null;
            try {
                long offset = partFile.isFile() ? partFile.length() : 0L;
                if (offset > EXPECTED_ZIP_BYTES) {
                    if (!partFile.delete()) throw new IOException("Не удалось удалить повреждённую загрузку");
                    offset = 0L;
                }
                if (offset == EXPECTED_ZIP_BYTES) {
                    if (EXPECTED_SHA256.equals(sha256(partFile))) return;
                    if (!partFile.delete()) throw new IOException("Контрольная сумма не совпала, файл не удалось очистить");
                    offset = 0L;
                }

                connection = (HttpURLConnection) new URL(DOWNLOAD_URL).openConnection();
                connection.setInstanceFollowRedirects(true);
                connection.setConnectTimeout(45000);
                connection.setReadTimeout(180000);
                connection.setRequestProperty("User-Agent", "RUSSIA-RP-Android-Launcher/2.0");
                connection.setRequestProperty("Accept-Encoding", "identity");
                if (offset > 0L) {
                    connection.setRequestProperty("Range", "bytes=" + offset + "-");
                }

                int responseCode = connection.getResponseCode();
                if (offset > 0L && responseCode == HttpURLConnection.HTTP_OK) {
                    // The host ignored Range. Restart cleanly instead of appending a second copy.
                    try (FileOutputStream ignored = new FileOutputStream(partFile, false)) { }
                    offset = 0L;
                } else if (offset > 0L && responseCode == HttpURLConnection.HTTP_PARTIAL) {
                    String contentRange = connection.getHeaderField("Content-Range");
                    String prefix = "bytes " + offset + "-";
                    if (contentRange == null || !contentRange.startsWith(prefix)
                            || !contentRange.endsWith("/" + EXPECTED_ZIP_BYTES)) {
                        throw new IOException("Сервер вернул неверный диапазон для продолжения загрузки");
                    }
                } else if (responseCode != HttpURLConnection.HTTP_OK) {
                    throw new IOException("Сервер загрузки ответил кодом " + responseCode);
                }

                long contentLength = connection.getContentLengthLong();
                long expectedResponseBytes = EXPECTED_ZIP_BYTES - offset;
                if (contentLength >= 0L && contentLength != expectedResponseBytes) {
                    throw new IOException("Сервер передал неожиданный размер части архива");
                }

                long downloaded = offset;
                try (InputStream input = new BufferedInputStream(connection.getInputStream(), BUFFER_SIZE);
                     OutputStream output = new BufferedOutputStream(
                             new FileOutputStream(partFile, offset > 0L), BUFFER_SIZE)) {
                    byte[] buffer = new byte[BUFFER_SIZE];
                    int read;
                    long lastUiUpdate = 0L;
                    while ((read = input.read(buffer)) != -1) {
                        output.write(buffer, 0, read);
                        downloaded += read;
                        if (downloaded > EXPECTED_ZIP_BYTES) {
                            throw new IOException("Сервер передал слишком много данных");
                        }
                        long now = System.currentTimeMillis();
                        if (now - lastUiUpdate >= 300L) {
                            lastUiUpdate = now;
                            int percent = (int) Math.min(49L,
                                    downloaded * 50L / EXPECTED_ZIP_BYTES);
                            postDetailedProgress(
                                    attempt == 1 ? "Скачивание игрового кэша"
                                            : "Продолжение загрузки · попытка " + attempt + "/" + MAX_DOWNLOAD_ATTEMPTS,
                                    percent, downloaded, EXPECTED_ZIP_BYTES, -1, 217, phaseStartedAt);
                        }
                    }
                    output.flush();
                }

                long actualSize = partFile.isFile() ? partFile.length() : 0L;
                if (actualSize != EXPECTED_ZIP_BYTES) {
                    throw new IOException("Связь прервалась: получено "
                            + formatBytes(actualSize) + " из " + formatBytes(EXPECTED_ZIP_BYTES));
                }

                String actualHash = sha256(partFile);
                if (EXPECTED_SHA256.equals(actualHash)) {
                    postProgress("Архив скачан и проверен. Начинаем распаковку...", 50);
                    return;
                }

                if (!partFile.delete()) {
                    throw new IOException("Контрольная сумма не совпала, не удалось перезапустить загрузку");
                }
                throw new IOException("Контрольная сумма не совпала. Архив будет скачан заново.");
            } catch (IOException error) {
                lastFailure = error;
                if (attempt >= MAX_DOWNLOAD_ATTEMPTS) break;
                long currentBytes = partFile.isFile() ? partFile.length() : 0L;
                postDetailedProgress("Соединение прервалось. Повторяем загрузку "
                                + attempt + "/" + MAX_DOWNLOAD_ATTEMPTS,
                        (int) Math.min(49L, currentBytes * 50L / EXPECTED_ZIP_BYTES),
                        currentBytes, EXPECTED_ZIP_BYTES, -1, 217, phaseStartedAt);
                try {
                    Thread.sleep(Math.min(12000L, 1500L << Math.min(attempt - 1, 3)));
                } catch (InterruptedException interrupted) {
                    Thread.currentThread().interrupt();
                    throw new IOException("Загрузка прервана", interrupted);
                }
            } finally {
                if (connection != null) connection.disconnect();
            }
        }

        throw new IOException("Не удалось скачать кэш после " + MAX_DOWNLOAD_ATTEMPTS
                + " попыток. " + (lastFailure == null ? "" : safeMessage(lastFailure)), lastFailure);
    }

    private boolean isValidArchive(File file) {
        try {
            return file.isFile() && file.length() == EXPECTED_ZIP_BYTES
                    && EXPECTED_SHA256.equals(sha256(file));
        } catch (Exception ignored) {
            return false;
        }
    }

    private String sha256(File file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = new BufferedInputStream(new FileInputStream(file), BUFFER_SIZE)) {
            byte[] buffer = new byte[BUFFER_SIZE];
            int read;
            while ((read = input.read(buffer)) != -1) digest.update(buffer, 0, read);
        }
        return toHex(digest.digest());
    }

    private void verifyArchive(File zipFile) throws Exception {
        if (!zipFile.isFile() || zipFile.length() != EXPECTED_ZIP_BYTES) {
            throw new IOException("Файл кэша неполный");
        }
        if (!EXPECTED_SHA256.equals(sha256(zipFile))) {
            throw new IOException("Контрольная сумма архива не совпадает");
        }
    }

    /**
     * The ZIP has one wrapper folder named "files/". The game engine's storage root is
     * getExternalFilesDir(null), and it expects models/imglist.dat directly below that root.
     * Strip only this wrapper level while extracting.
     */
    private void extractToStage(File zipFile, File stageDir) throws Exception {
        if (!stageDir.mkdirs() && !stageDir.isDirectory()) {
            throw new IOException("Не удалось подготовить папку распаковки");
        }
        File canonicalRoot = stageDir.getCanonicalFile();
        String rootPrefix = canonicalRoot.getPath() + File.separator;
        long written = 0L;
        int entries = 0;
        int totalEntries = 0;
        final long phaseStartedAt = android.os.SystemClock.elapsedRealtime();

        try (ZipInputStream input = new ZipInputStream(
                new BufferedInputStream(new FileInputStream(zipFile)))) {
            ZipEntry entry;
            byte[] buffer = new byte[BUFFER_SIZE];
            long lastUiUpdate = 0L;

            while ((entry = input.getNextEntry()) != null) {
                totalEntries++;
                String name = entry.getName();
                if (name == null || name.isEmpty() || name.contains("\\")) {
                    throw new IOException("Некорректный путь в архиве");
                }
                if (name.startsWith("/") || name.startsWith("\\")) {
                    throw new IOException("Архив содержит абсолютный путь");
                }

                String relative;
                if (name.equals("files/") || name.equals("files")) {
                    input.closeEntry();
                    continue;
                } else if (name.startsWith("files/")) {
                    relative = name.substring("files/".length());
                } else {
                    throw new IOException("Неожиданная структура кэша: " + name);
                }

                if (relative.isEmpty()) {
                    input.closeEntry();
                    continue;
                }
                String[] parts = relative.split("/");
                for (String part : parts) {
                    if ("..".equals(part) || ".".equals(part)) {
                        throw new IOException("Архив содержит небезопасный путь");
                    }
                }

                File outputFile = new File(stageDir, relative).getCanonicalFile();
                if (!outputFile.getPath().startsWith(rootPrefix)) {
                    throw new IOException("Выход файла за пределы папки распаковки");
                }

                if (entry.isDirectory()) {
                    if (!outputFile.isDirectory() && !outputFile.mkdirs()) {
                        throw new IOException("Не удалось создать папку кэша");
                    }
                } else {
                    File parent = outputFile.getParentFile();
                    if (parent == null || (!parent.isDirectory() && !parent.mkdirs())) {
                        throw new IOException("Не удалось создать папку файла кэша");
                    }
                    try (OutputStream output = new BufferedOutputStream(new FileOutputStream(outputFile))) {
                        int read;
                        while ((read = input.read(buffer)) != -1) {
                            output.write(buffer, 0, read);
                            written += read;
                            if (written > EXPECTED_UNPACKED_BYTES) {
                                throw new IOException("Размер распакованных данных больше ожидаемого");
                            }
                            long now = System.currentTimeMillis();
                            if (now - lastUiUpdate >= 250L) {
                                lastUiUpdate = now;
                                int percent = 50 + (int) Math.min(48L, written * 48L / EXPECTED_UNPACKED_BYTES);
                                postDetailedProgress("Распаковка игровых файлов", percent,
                                        written, EXPECTED_UNPACKED_BYTES, entries, 217, phaseStartedAt);
                            }
                        }
                    }
                    entries++;
                }
                input.closeEntry();
            }
        }

        if (written != EXPECTED_UNPACKED_BYTES) {
            throw new IOException("Распаковка неполная: " + written + " из " + EXPECTED_UNPACKED_BYTES + " байт");
        }
        if (totalEntries != 219 || entries < 1) {
            throw new IOException("Количество записей в кэше не совпадает: " + totalEntries);
        }

        File models = new File(stageDir, "models/imglist.dat");
        File archives = new File(stageDir, "Textures/archives.dat");
        if (!models.isFile() || !archives.isFile()) {
            throw new IOException("В архиве отсутствуют обязательные файлы models/imglist.dat или Textures/archives.dat");
        }
        postProgress("Проверка игровых файлов...", 99);
    }

    private void installStage(Context context, File base, File stageDir, File backupDir) throws Exception {
        File[] children = stageDir.listFiles();
        if (children == null || children.length == 0) {
            throw new IOException("Распакованный кэш пуст");
        }
        if (!backupDir.mkdirs() && !backupDir.isDirectory()) {
            throw new IOException("Не удалось подготовить резервную папку");
        }

        List<String> replaced = new ArrayList<>();
        try {
            for (File staged : children) {
                String name = staged.getName();
                if ("SAMP".equalsIgnoreCase(name)) {
                    mergeMissingFiles(staged, new File(base, name));
                    continue;
                }

                File target = new File(base, name);
                File backup = new File(backupDir, name);
                if (target.exists()) {
                    if (!target.renameTo(backup)) {
                        throw new IOException("Не удалось сохранить прежнюю папку " + name);
                    }
                }
                if (!staged.renameTo(target)) {
                    if (backup.exists()) backup.renameTo(target);
                    throw new IOException("Не удалось установить папку " + name);
                }
                replaced.add(name);
            }
        } catch (Exception error) {
            rollbackNamed(base, backupDir, replaced);
            throw error;
        }

        Utils.prepareClientSettings(context);
        if (!Utils.hasNewCache(base)) {
            rollbackNamed(base, backupDir, replaced);
            throw new IOException("Кэш не прошёл проверку после установки");
        }
        if (!new File(base, "SAMP/settings.ini").isFile()) {
            rollbackNamed(base, backupDir, replaced);
            throw new IOException("Не создался файл настроек игры");
        }
    }

    private void mergeMissingFiles(File source, File target) throws IOException {
        if (source.isDirectory()) {
            if (!target.exists() && !target.mkdirs()) {
                throw new IOException("Не удалось создать папку SAMP");
            }
            File[] children = source.listFiles();
            if (children == null) return;
            for (File child : children) {
                mergeMissingFiles(child, new File(target, child.getName()));
            }
        } else if (!target.exists()) {
            File parent = target.getParentFile();
            if (parent != null && !parent.isDirectory() && !parent.mkdirs()) {
                throw new IOException("Не удалось создать папку настроек");
            }
            try (InputStream input = new FileInputStream(source);
                 OutputStream output = new FileOutputStream(target)) {
                byte[] buffer = new byte[8192];
                int read;
                while ((read = input.read(buffer)) != -1) output.write(buffer, 0, read);
            }
        }
    }

    private void rollbackInstall(File base, File backupDir) {
        if (backupDir == null || !backupDir.isDirectory()) return;
        File[] backups = backupDir.listFiles();
        if (backups == null) return;
        for (File backup : backups) {
            File current = new File(base, backup.getName());
            deleteRecursively(current);
            backup.renameTo(current);
        }
        deleteRecursively(backupDir);
    }

    private void rollbackNamed(File base, File backupDir, List<String> replaced) {
        List<String> reverse = new ArrayList<>(replaced);
        Collections.reverse(reverse);
        for (String name : reverse) {
            File current = new File(base, name);
            File backup = new File(backupDir, name);
            deleteRecursively(current);
            if (backup.exists()) backup.renameTo(current);
        }
    }

    private void postProgress(String text, int percent) {
        postUi(() -> {
            if (binding == null) return;
            binding.loadingText.setText(text);
            binding.loadingPercent.setText(String.format(Locale.US, "%d%%", percent));
            binding.progressBar.setProgress(percent);
        });
    }

    private void postDetailedProgress(String phase, int percent, long completedBytes,
                                      long totalBytes, int completedFiles, int totalFiles,
                                      long startedAt) {
        final long elapsedMs = Math.max(1L,
                android.os.SystemClock.elapsedRealtime() - startedAt);
        final long bytesPerSecond = completedBytes * 1000L / elapsedMs;
        final long remainingBytes = Math.max(0L, totalBytes - completedBytes);
        final long etaSeconds = bytesPerSecond > 0L
                ? (remainingBytes + bytesPerSecond - 1L) / bytesPerSecond : -1L;

        StringBuilder details = new StringBuilder(phase);
        details.append("\\n").append(formatBytes(completedBytes))
                .append(" / ").append(formatBytes(totalBytes));
        if (totalFiles > 0) {
            if (completedFiles < 0) {
                details.append("\\nФайлов к установке: ").append(totalFiles);
            } else {
                details.append("\\nФайлов распаковано: ").append(completedFiles)
                        .append(" из ").append(totalFiles)
                        .append("\\nОсталось файлов: ").append(Math.max(0, totalFiles - completedFiles));
            }
        }
        if (bytesPerSecond > 0L) {
            details.append("\\nСкорость: ").append(formatBytes(bytesPerSecond)).append("/с");
        }

        final String detailText = details.toString();
        final String etaText = etaSeconds < 0L
                ? "расчёт времени" : "≈ " + formatDuration(etaSeconds);
        postUi(() -> {
            if (binding == null) return;
            binding.loadingText.setText(detailText);
            binding.loadingPercent.setText(String.format(Locale.US, "%d%% · %s", percent, etaText));
            binding.progressBar.setProgress(percent);
        });
    }

    private static String formatBytes(long bytes) {
        if (bytes < 1024L) return bytes + " Б";
        double value = bytes;
        String[] units = {"Б", "КБ", "МБ", "ГБ"};
        int unit = 0;
        while (value >= 1024.0 && unit < units.length - 1) {
            value /= 1024.0;
            unit++;
        }
        return String.format(Locale.US, unit >= 2 ? "%.1f %s" : "%.0f %s", value, units[unit]);
    }

    private static String formatDuration(long seconds) {
        if (seconds < 60L) return seconds + " сек.";
        long minutes = (seconds + 59L) / 60L;
        if (minutes < 60L) return minutes + " мин.";
        long hours = minutes / 60L;
        return hours + " ч. " + (minutes % 60L) + " мин.";
    }

    private void showInstalled() {
        if (binding != null) {
            binding.loadingText.setText("Кэш RUSSIA RP установлен");
            binding.loadingPercent.setText("100%");
            binding.progressBar.setProgress(100);
        }
        if (!isAdded()) return;
        Toast.makeText(requireContext(), "Кэш установлен. Нажмите ИГРАТЬ.", Toast.LENGTH_LONG).show();
        requireActivity().getSupportFragmentManager()
                .beginTransaction()
                .replace(R.id.fragmentContainer, new MainFragment())
                .commit();
    }

    private void showError(String message) {
        if (binding != null) {
            binding.loadingText.setText(message);
            binding.loadingPercent.setText("Ошибка");
        }
        if (isAdded()) {
            Toast.makeText(requireContext(), message, Toast.LENGTH_LONG).show();
        }
    }

    private void postUi(Runnable action) {
        mainHandler.post(action);
    }

    private String safeMessage(Exception error) {
        String message = error.getMessage();
        if (message == null || message.trim().isEmpty()) return "Не удалось установить кэш. Проверьте интернет и память.";
        if (message.length() > 160) message = message.substring(0, 160);
        return message;
    }

    private static String toHex(byte[] bytes) {
        StringBuilder result = new StringBuilder(bytes.length * 2);
        for (byte value : bytes) result.append(String.format(Locale.US, "%02x", value & 0xff));
        return result.toString();
    }

    private static void deleteRecursively(File file) {
        if (file == null || !file.exists()) return;
        if (file.isDirectory()) {
            File[] children = file.listFiles();
            if (children != null) {
                for (File child : children) deleteRecursively(child);
            }
        }
        file.delete();
    }

    @Override
    public void onDestroyView() {
        binding = null;
        super.onDestroyView();
    }
}
