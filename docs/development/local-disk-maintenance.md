# Локальный диск Windows: Docker и кеши разработки

Инструкция 2026-11-14. Команды очистки пользователь выполняет отдельно; они не являются частью запуска продукта. Наличие файла в кеше не доказывает, что он создан работой над этим проектом.

## Что занимает место

Код, `node_modules`, Python-окружение и локальные артефакты проекта лежат на F:. На C: могут оставаться виртуальный диск Docker Desktop, кеши npm/pip, браузеры Playwright, файлы `%TEMP%` и данные Codex. Проверенный срез до дополнительной очистки: Docker VHDX 19.94 GiB, npm-cache 8.69 GiB, pip-cache 1.50 GiB, Playwright 0.72 GiB, Temp 3.61 GiB. Почти весь npm-cache существовал до 12 ноября. Эти размеры — текущие логические размеры файлов, а не доказанный прирост и не обещание освобождения такого же количества места.

`verify_delivery.py` создаёт уникальные временные Compose-проекты и в `finally` выполняет их `down --volumes`. Образы/кеш сборки остаются; старые тома иных ручных проверок и других проектов скрипт не удаляет. Основной `hr-demo` не затрагивается.

## Обычная очистка

В PowerShell, когда не идёт установка зависимостей/сборка:

```powershell
docker system df
docker builder prune -a
docker image prune -a
npm cache clean --force
& 'F:\Projects from JetBrains\hr-assistant\backend\.venv\Scripts\python.exe' -m pip cache purge
docker system df
```

Docker спросит подтверждение. Здесь не удаляются тома БД или установленные зависимости. Неиспользуемые образы и кеш могут потребовать повторной загрузки/сборки. Общая очистка томов (`docker volume prune -a`, `docker system prune --volumes`) не заменяет выбор конкретной ненужной тестовой БД: в Docker есть данные и других проектов. Сначала проверить список `docker volume ls` и связь тома с экземпляром; пользовательский `hr-demo_demo-postgres-data` сохранять, если нужны его данные.

Playwright пока нужен браузерным проверкам. Каталоги `.cache`, `.codex` и Temp не следует целиком удалять по предположению: там есть данные других программ, активные файлы и история. Файл подкачки и гибернации Windows не относятся к артефактам репозитория.

## Если Docker очищен, а место Windows не вернулось

Удаление объектов внутри WSL не всегда сразу уменьшает файл динамического виртуального диска. Проверенный путь этого компьютера: `C:\Users\raket\AppData\Local\Docker\wsl\disk\docker_data.vhdx`. Сам файл не удалять: внутри находятся и сохранённые БД.

После завершения работы с Docker и резервирования нужных БД можно сжать отключённый динамический диск штатной командой Windows:

1. Завершить Docker Desktop через Quit, закрыть приложения, использующие WSL.
2. В PowerShell выполнить `wsl --shutdown` — это остановит все дистрибутивы WSL.
3. Открыть терминал администратора, запустить `diskpart`, затем последовательно в его интерактивном приглашении:

```text
select vdisk file="C:\Users\raket\AppData\Local\Docker\wsl\disk\docker_data.vhdx"
compact vdisk
exit
```

4. Запустить Docker Desktop, проверить сохранённые проекты и свободное место. Если диск занят или сжатие не поддерживается, не обходить ошибку удалением/форматированием диска. Фактический выигрыш не гарантирован и зависит от свободных блоков внутри VHDX.

Источники: [Docker system df](https://docs.docker.com/reference/cli/docker/system/df/), [builder prune](https://docs.docker.com/reference/cli/docker/builder/prune), [image prune](https://docs.docker.com/reference/cli/docker/image/prune/), [npm cache](https://docs.npmjs.com/cli/cache/), [pip cache](https://pip.pypa.io/en/stable/cli/pip_cache/), [Microsoft compact vdisk](https://learn.microsoft.com/windows-server/administration/windows-commands/compact-vdisk).
