# RUSSIA RP — Android Launcher + Game Client

Репозиторий предназначен для Android-лаунчера и клиентской части RUSSIA RP.

## Состав исходников

В исходном архиве проекта есть Android-приложение, Gradle Wrapper, ресурсы лаунчера, игровые assets и нативные библиотеки клиента для ARMv7/ARM64. Эти файлы должны находиться в корне репозитория в стандартной структуре Gradle-проекта:

- `app/`
- `gradle/`
- `build.gradle`
- `settings.gradle`
- `gradle.properties`
- `gradlew`

## Сборка APK

После добавления полного исходного дерева откройте вкладку **Actions** и запустите **Android launcher build**. Workflow собирает debug APK командой `./gradlew assembleDebug` и публикует APK как artifact.

## Важно

Сейчас репозиторий содержит инфраструктуру сборки, но полный Android-проект и бинарные файлы клиента ещё не загружены в GitHub. Не считать APK собранным, пока успешный workflow не появится во вкладке Actions.

Файл `app/google-services.json` перед публикацией нужно проверить и при необходимости заменить на конфигурацию Firebase проекта RUSSIA RP. Не добавляйте приватные ключи, keystore или пароли в репозиторий.
