# Yandex Disk Camera Upload для Home Assistant

Кастомная интеграция Home Assistant для загрузки снимка с камеры на Яндекс.Диск.

## Что умеет

- Настройка через UI: OAuth-токен Яндекс.Диска, камера, папка, имя файла.
- Кнопка ручной отправки снимка.
- Сервис `yandex_disk_camera.upload_snapshot` для автоматизаций.
- Сенсор статуса загрузки.
- Защита от параллельных запусков: если загрузка уже идёт, повторный запуск не стартует.
- Не требует long-lived token Home Assistant: снимок берётся через внутренний camera API HA.

## Установка

1. Распакуйте архив.
2. Скопируйте папку:

```text
custom_components/yandex_disk_camera
```

в папку Home Assistant:

```text
/config/custom_components/yandex_disk_camera
```

3. Перезапустите Home Assistant.
4. Откройте:

```text
Настройки → Устройства и службы → Добавить интеграцию
```

5. Найдите:

```text
Yandex Disk Camera Upload
```

6. Укажите:
   - OAuth-токен Яндекс.Диска;
   - камеру, например `camera.cam3`;
   - папку, например `/Camera3`;
   - имя файла, например `camera3.jpg`;
   - перезаписывать файл или нет.

## Сервис для автоматизаций

```yaml
actions:
  - action: yandex_disk_camera.upload_snapshot
    data:
      camera_entity: camera.cam3
      path: /Camera3
      filename: camera3.jpg
      overwrite: true
      create_folder: true
```

Если параметры не передавать, будут использованы настройки из UI.

```yaml
actions:
  - action: yandex_disk_camera.upload_snapshot
```

## Создаваемые сущности

Примерно:

```text
button.yandex_disk_camera_upload_snapshot
sensor.yandex_disk_camera_upload_status
```

Имена могут отличаться в зависимости от имени устройства и настроек Home Assistant.

## Важно

Не ставьте загрузку на Яндекс.Диск каждые 5 секунд без необходимости. Интеграция защищена от параллельных запусков, но облачный API и сеть лучше не нагружать постоянными загрузками. Для режима 5 секунд лучше использовать событие: движение, тревога, кнопка, расписание или throttling в автоматизации.
