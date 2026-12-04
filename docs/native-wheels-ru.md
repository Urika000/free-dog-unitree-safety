# Нативные wheel 0.1.0b2

## Причина исправления

В beta.1 публичный wheel имел тег `py3-none-any` и содержал только Python-часть Free-Dog. `robot_interface` собирался лишь при запуске `install.sh`. Наличие `ucl` и импорт класса `Go1Client` не означали, что его можно создать. В beta.2 опубликованию подлежат два платформенных wheel с верхнеуровневым модулем `robot_interface`, каждый для своей аппаратной архитектуры. Python-wheel используется как промежуточный артефакт сборки. Код `ucl/`, включая порядок вызовов защиты, транспорт и сериализацию, в этом исправлении сохранён.

## Лицензия и происхождение

В wheel включён официальный `python_wrapper/python_interface.cpp`, собранный с поставляемой Unitree статической библиотекой нужной архитектуры на SHA `4539a6c10dfbc9781cea6fcb7d51bc6ddc6f71e1`. BSD 3-Clause в этом коммите разрешает бинарное распространение при сохранении уведомления, условий и отказа от гарантий. Эти тексты и применимые уведомления зависимостей включены в `.dist-info` каждого wheel. [Лицензия Unitree](https://github.com/unitreerobotics/unitree_legged_sdk/blob/4539a6c10dfbc9781cea6fcb7d51bc6ddc6f71e1/LICENSE) · [Уведомления](../THIRD_PARTY_NOTICES.md)

## Динамические зависимости

| Wheel | Прямые ELF-зависимости | Максимальные версии символов модуля |
| --- | --- | --- |
| `cp310-cp310-linux_x86_64` | `libstdc++.so.6`, `libgcc_s.so.1`, `libc.so.6`, `ld-linux-x86-64.so.2` | GLIBC_2.32, GLIBCXX_3.4.29, CXXABI_1.3.13, GCC_3.0 |
| `cp310-cp310-linux_aarch64` | `libstdc++.so.6`, `libgcc_s.so.1`, `libc.so.6`, `ld-linux-aarch64.so.1` | GLIBC_2.32, GLIBCXX_3.4.29, CXXABI_1.3.13, GCC_3.0 |

Транзитивно загрузчик также разрешает `libm.so.6`. В расширениях отсутствуют RPATH/RUNPATH. Символы Python предоставляет запущенный CPython 3.10. Отдельных динамических библиотек Unitree, Boost и msgpack, либо CUDA, ROS 2 и MuJoCo, для импорта не нужно. Системные библиотеки предоставляются ОС. Wheel использует Linux-теги для заявленной конфигурации Ubuntu 22.04. [Теги совместимости Python](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/)

## Сборка

На каждой архитектуре в Ubuntu 22.04 с CPython 3.10 и зависимостями из README подготовьте исходники Unitree на фиксированном SHA. В окружении сборки:

```bash
python -m pip install 'pybind11==2.13.6' 'build==1.2.2.post1' 'wheel==0.45.1'
python -m build --outdir /tmp/go1-stage
tools/build_robot_interface.sh /tmp/unitree-go1 /tmp/go1-binding
python tools/package_native_wheel.py /tmp/go1-stage/*-py3-none-any.whl \
    /tmp/go1-binding/robot_interface.cpython-310-*.so dist/0.1.0b2
```

Артефакты предварительного релиза — два платформенных wheel, sdist и `SHA256SUMS`. Архив исходников сохраняет `install.sh` для локальной сборки. Расширение проверяется на соответствие ELF и CPython-тега при упаковке.

## Офлайн-приёмка

- Оба wheel установлены командой pip в новые venv без `robot_interface` и без копирования дополнительных библиотек. x86_64 проверен в Ubuntu 22.04. aarch64 проверен в Linux под QEMU, а системные ELF-зависимости дополнительно разрешены загрузчиком Ubuntu 22.04 aarch64.
- В обоих окружениях `pip check` прошёл, нативный модуль загрузился при `LD_BIND_NOW=1`, штатный `PositionLimit` ограничил тестовый угол, а `PowerProtect` вернул штатный результат на тестовых данных. Прошли по 16 автоматических тестов, включая реальные записи Go1 Pro и UDP loopback.
- В отдельном venv с промежуточным Python-wheel без `robot_interface` создание `Go1Client` завершилось `ModuleNotFoundError` до открытия UDP-сокета. Прямой вызов оригинального транспорта остаётся отдельным интерфейсом.
- Проверена также установка x86_64 из wheel с `crcmod` из исходного архива при недоступном C-компиляторе. Зависимость установилась в чистом Python-варианте.
- Физический Jetson и Go1 на этом этапе не использовались. Тег и артефакты подготовлены локально.
