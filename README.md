# Free-Dog Unitree Safety для Go1 Pro

Минимальная Python-библиотека низкоуровневого управления Unitree Go1 Pro на базе Free-Dog SDK. Один вызов `send_safe()` читает актуальную телеметрию, вызывает штатные `PositionLimit` и `PowerProtect`, затем отправляет один пакет через Free-Dog. Референсный фактор 9 соответствует Walk These Ways. Таймауты, сетевые адреса и выбранный фактор задаёт организатор.

У библиотеки нет фонового цикла. Чтение телеметрии и отправку вызывают в собственных потоках, таймерах или callbacks. ROS 2 нужен только для примера интеграции.

## Установка на Ubuntu 22.04

На x86_64 и Jetson aarch64 с Ubuntu 22.04 используется штатный Python 3.10. Для Jetson пример подходящей системы — JetPack 6.2.1 с Ubuntu 22.04 и ядром Linux 5.15. [Документация NVIDIA](https://docs.nvidia.com/jetson/jetpack/6.2.1/introduction/index.html)

Из корня этого репозитория:

```bash
sudo apt install build-essential python3-dev python3-venv libboost-dev libmsgpack-dev git
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
python3 -m pip install . 'pybind11==2.13.6'

git clone --branch go1 https://github.com/unitreerobotics/unitree_legged_sdk.git /tmp/unitree-go1
git -C /tmp/unitree-go1 checkout 4539a6c10dfbc9781cea6fcb7d51bc6ddc6f71e1
tools/build_robot_interface.sh /tmp/unitree-go1 "$VIRTUAL_ENV/lib/python3.10/site-packages"
python3 -c 'import robot_interface; from ucl.go1 import Go1Client'
```

Скрипт выбирает статическую библиотеку Unitree по архитектуре и собирает модуль для текущего Python. Бинарники Unitree из upstream предназначены для CPython 3.8, поэтому для Ubuntu 22.04 и ROS 2 Humble используется пересборка. Python-wheel SDK общий для обеих архитектур. Его можно собрать командой `python3 -m pip wheel --no-deps . -w dist` и установить из файла с помощью pip. В wheel входит Python-код Free-Dog, автономно устанавливаются `crcmod` и соответствующий модуль `robot_interface`. [Репозиторий Unitree](https://github.com/unitreerobotics/unitree_legged_sdk/tree/4539a6c10dfbc9781cea6fcb7d51bc6ddc6f71e1)

## Использование

Для примеров с сокетом передайте JSON-конфигурацию организатора. `local` — локальные IPv4 и UDP-порт, `peer` — IPv4 и порт MCU, `state_timeout` и `command_timeout` — положительные интервалы в секундах. Порядок команд FR, FL, RR, RL, в каждой лапе hip, thigh, calf. Продолжительность и ответственность за исходящие команды определяются приложением.

```python
from time import monotonic

from ucl.go1 import Go1Client, SendResult

with Go1Client(local=local, peer=peer, state_timeout=state_timeout,
               command_timeout=command_timeout, power_factor=9) as go1:
    state = go1.read_telemetry()             # LowState или None
    if state is not None:
        targets = policy(state)             # 12 объектов ucl.complex.motorCmd
        result = go1.send_safe(targets, command_at=monotonic())
        if result is SendResult.POWER_TRIPPED:
            report_trip()
```

`command_at` передаётся по монотонным часам с момента формирования конкретной команды. Если команда проходит через очередь приложения, передавайте исходную метку. `Rejected` сообщает об отказе, при котором команда не отправлена. `POWER_TRIPPED` означает, что драйвер передал локальному UDP-сокету один штатно изменённый пакет с режимом 0. Сеанс блокирует последующие команды, даже если локальная отправка этого пакета дала `OSError`. На одну отправку требуется новый `tick`. Потери, повторы и изменения порядка допустимо обрабатывать на стороне приложения.

- [Чтение телеметрии](examples/read_telemetry.py) · `python3 examples/read_telemetry.py --capture FRAME.bin` для записи или `python3 examples/read_telemetry.py --config CONFIG.json` для живого потока.
- [Отправка одной защищённой команды](examples/send_safe.py) · `python3 examples/send_safe.py CONFIG.json TARGETS.json`. Массив целей содержит 12 объектов с полями `q`, `dq`, `tau`, `Kp`, `Kd`.
- Если MCU ждёт первого кадра, приложение может явно вызвать `request_telemetry()` или передать примеру `--request-telemetry`. Метод отправляет один низкоуровневый кадр с нулевыми параметрами и `mode=0` на всех приводах; этот вызов способен изменить их режим. Старт сокета, чтение состояния и закрытие соединения сами по себе пакетов не отправляют.

## ROS 2 Humble

После установки ROS 2 Humble и активации той же среды запустите [пример ноды](examples/ros2_humble.py), указав собственный период публикации:

```bash
source /opt/ros/humble/setup.bash
source .venv/bin/activate
python3 examples/ros2_humble.py CONFIG.json --telemetry-period 0.02
```

Нода публикует `sensor_msgs/JointState` в `joint_states`. В `go1_targets` она принимает `std_msgs/Float64MultiArray` из 60 значений, по `q, dq, tau, Kp, Kd` на каждый сустав. На полученное сообщение приходится одна попытка отправки; таймер примера публикует только телеметрию. Возраст целей в примере отсчитывается от входа в callback. При наличии межпроцессной очереди с собственными временными гарантиями участник может передавать исходную метку создания команды через свой интерфейс. Аргумент `--request-telemetry` вызывает явный стартовый пакет.

## Офлайн-тесты и ограничения

```bash
python3 -m unittest discover -s tests -v
GO1_CAPTURE_DIR=/path/to/real_telemetry python3 -m unittest discover -s tests -v
python3 -m tools.safety_frequency
```

Тесты транспорта используют только loopback. SDK прекращает отправку при просрочке телеметрии, просрочке команды или остановке вызовов приложения. Поведение физического MCU после последней принятой команды остаётся открытым. Риски самоколлизий оцениваются отдельно. [Технический отчёт этого этапа](docs/minimal-sdk-ru.md) · [Автономный PoC и результаты на реальных кадрах](docs/unitree-safety-ru.md)
