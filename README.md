# SenchEmotes

[Сборки GitHub Actions](https://github.com/senchsus/SenchEmotes/actions/workflows/motion.yml) → успешный запуск → Artifacts → SenchEmotes. Распакуйте внешний архив. Для установки нужен полный [VI Emotes v1.2](https://github.com/skicarver522/VI-Emotes/releases/tag/v1.2) с VISE для GTA VI 1.0.2.1. Сохраните исходный scripts/vi_emotes.luau и распакуйте SenchEmotes-3D.zip поверх VI Emotes. Скрипт sench_emotes.luau из раннего прототипа одновременно не ставьте.

Удерживайте B при стандартных настройках. Слоты 3–7 используют клипы и звук VI Emotes (Take the L, Fresh, Billy Bounce, Get Griddy, Jabba Switchway). В слотах 1, 2, 8, 9 движения восстановлены по одному ракурсу через MediaPipe Pose. Музыка из видео. Повороты костей приблизительные, перемещение таза и пальцы отдельно не отслеживаются. Возможны скольжение стоп и ошибки при переворотах. На персонажах в игре не проверено.

capture.py создаёт массивы точек суставов, render.py собирает VIAN и заменяет аудиослоты в промежуточной сборке make_3d.py. Старый INSTALL-3D.md относится только к промежуточной версии.