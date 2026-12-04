# Free-Dog Unitree Safety для Go1 Pro

Предварительный релиз **0.1.0b3**. Пакет предназначен для собственных контроллеров, RL-политик и ROS 2 Humble на Unitree Go1 Pro. От оригинального Free-Dog SDK он отличается защищённой низкоуровневой отправкой через `Go1Client.send_safe()` и проверенным декодированием низкоуровневой телеметрии. Оригинальные UDP-транспорт, сериализация HighCmd и LowCmd и алгоритм CRC доступны через модули `ucl`.

```text
LowState UDP → проверка кадра и свежести → Unitree LowState
12 целей → Unitree LowCmd → PositionLimit → PowerProtect → LowCmd UDP

HighCmd → оригинальный Free-Dog UDP → Legged_sport
```

SDK не является сертифицированной системой функциональной безопасности. Таймеры, частоту отправки, потоки и алгоритмы пользователь определяет в своём приложении. ROS 2 и MuJoCo для установки пакета не требуются.

## Установка

На Ubuntu 22.04 x86_64 или Jetson aarch64 с CPython 3.10 создайте venv и установите wheel для своей архитектуры из GitHub Release:

```bash
python3.10 -m venv .venv
source .venv/bin/activate
python -m pip install "https://github.com/Urika000/free-dog-unitree-safety/releases/download/v0.1.0-beta.3/free_dog_unitree_safety-0.1.0b3-cp310-cp310-linux_$(uname -m).whl"
python -c 'import robot_interface; from ucl.go1 import Go1Client'
```

Скачанный wheel можно установить локально командой `python -m pip install ./free_dog_unitree_safety-0.1.0b3-cp310-cp310-linux_$(uname -m).whl`. Оба wheel содержат `robot_interface` с оригинальным Unitree Safety. Установите `python3.10-venv`, если в системе отсутствует модуль `venv`. Среду aarch64 проверили под QEMU, физический Jetson остаётся вне этой проверки. [Документация NVIDIA](https://docs.nvidia.com/jetson/jetpack/6.2.1/introduction/index.html)

### Сборка из исходников

Распакуйте исходный архив или клонируйте репозиторий. Из корня установите зависимости ОС и запустите сборку в venv:

```bash
sudo apt install build-essential python3.10-dev python3.10-venv libboost-dev libmsgpack-dev git
./install.sh .venv
source .venv/bin/activate
```

`install.sh` загружает Unitree SDK на SHA `4539a6c10dfbc9781cea6fcb7d51bc6ddc6f71e1` и собирает `robot_interface` в тот же venv. Обычная установка sdist через pip собирает только Python-часть. [Состав wheel и проверка зависимостей](docs/native-wheels-ru.md)

## Ethernet и выбор режима

Подключите Go1 Pro по Ethernet. Настройте выделенный интерфейс компьютера статическим адресом в подсети `192.168.123.0/24`, например `192.168.123.16/24`, если он свободен. Проверьте маршрут с `ip route get 192.168.123.10` или `ip route get 192.168.123.161` для нужного режима. Шлюз и Wi-Fi робота для этой конфигурации не требуются.

| Режим | Назначение | Endpoint и флаг исходящей команды |
| --- | --- | --- |
| Низкоуровневый | 12 суставных целей, собственное управление или RL. Защищённый API `Go1Client` | `192.168.123.10:8007`, UDP, `0xFF` |
| Высокоуровневый | Штатная походка Legged_sport, `highCmd` | `192.168.123.161:8082`, UDP, `0x00` |

Используйте **один режим за раз**. Перед переключением остановите предыдущие процессы и публикации, убедитесь в готовности робота и только затем запускайте следующий режим. SDK не координирует независимые процессы управления. Для высокоуровневого управления используется штатный Ethernet-сценарий на Legged_sport 1.38.0.

## Низкоуровневый API

`### Создание конфигурации

Для запуска низкоуровневых примеров необходимо создать файл `CONFIG.json` в корневой директории репозитория.

Выполните команду:

```bash
cat > CONFIG.json <<'EOF'
{
    "local": ["192.168.123.16", 8090],
    "peer": ["192.168.123.10", 8007],
    "state_timeout": 0.02,
    "command_timeout": 0.05,
    "power_factor": 9
}
EOF
```

Назначение параметров:

| Параметр | Описание |
| --- | --- |
| `local` | IP-адрес компьютера и локальный UDP-порт |
| `peer` | IP-адрес и UDP-порт контроллера Go1 Pro |
| `state_timeout` | Максимальный допустимый возраст телеметрии, с |
| `command_timeout` | Максимальный допустимый возраст команды, с |
| `power_factor` | Коэффициент штатной защиты Unitree PowerProtect |

Замените `192.168.123.16` на фактический IP-адрес вашего Ethernet-интерфейса, подключённого к роботу. Проверить сетевые адреса можно командой:

```bash
ip -br -4 addr
```

При необходимости отредактируйте конфигурацию:

```bash
nano CONFIG.json
```

После создания файла проверьте получение телеметрии:

```bash
python3 examples/read_telemetry.py --config CONFIG.json
```

Если поток LowState отсутствует, выполните явную инициализацию обмена:

```bash
python3 examples/read_telemetry.py --config CONFIG.json \
    --request-telemetry --enable-motion --wait 10
```

Внимание: явная инициализация отправляет стартовый пакет, способный изменить режим приводов. Выполняйте её только на надёжно закреплённом роботе со свободными лапами и доступной независимой аварийной остановкой.

- `read_telemetry()` возвращает свежий `LowState` или `None`.
- `send_safe(commands, command_at=...)` принимает 12 объектов `ucl.complex.motorCmd` и монотонную метку создания или приёма пользовательской команды. При отказе возникает `Rejected`, кадр не отправляется. После I/O сбоя возможен `OSError`. На одну активную команду требуется новый `tick`.
- `SendResult.SENT` означает передачу активного кадра локальному сокету. `SendResult.POWER_TRIPPED` означает передачу одного аварийного кадра сокету и блокировку следующих активных команд. `tripped` показывает блокировку, в том числе после ошибки отправки аварийного кадра.
- `request_telemetry()` явно отправляет стартовый пакет с нулевыми параметрами и `mode=0`. Этот вызов может изменить режим приводов. Пассивное чтение и закрытие соединения пакетов не отправляют.

Порядок суставов — FR, FL, RR, RL. В каждой лапе — hip, thigh, calf. `FR_0` — первый сустав. `q` измеряется в рад, `dq` в рад/с, `tau` в Н·м, `Kp` в Н·м/рад, `Kd` в Н·м·с/рад. Команды сервоприводам используют `mode=10`. В телеметрии `tauEst` — оценка момента.

### Примеры

Скачивание примеров из репозитория.
```
git clone --branch v0.1.0-beta.3 --depth 1 \
    https://github.com/Urika000/free-dog-unitree-safety.git

cd free-dog-unitree-safety
```

Флаг `--enable-motion` подтверждает явное разрешение на отправку. 

```bash
# Пассивное чтение телеметрии
python3 examples/read_telemetry.py --config CONFIG.json

# Явная инициализация низкоуровневого обмена
python3 examples/read_telemetry.py --config CONFIG.json \
    --request-telemetry --enable-motion --wait 10

# Чтение записанного кадра
python3 examples/read_telemetry.py --capture FRAME.bin

# Офлайн-проверка ограничителя суставов
python3 examples/position_limit.py \
    0 .8 -1.6 0 .8 -1.6 0 .8 -1.6 0 .8 -1.6

# Удержание текущей позы в течение 5 секунд
python3 examples/low_position.py CONFIG.json \
    --enable-motion --request-telemetry --wait 10 \
    --period .002 --seconds 5

# Изменение угла первого сустава на 5 градусов
python3 examples/low_position.py CONFIG.json \
    --enable-motion --request-telemetry --wait 10 \
    --period .002 --seconds 5 --joint 0 --delta-deg 5
```

`TARGETS.json` содержит 12 объектов с полями `q,dq,tau,Kp,Kd`. Пример `low_position.py` использует Kp=5 и Kd=0,5 и прекращает отправку по завершении или при отказе. Команда смещения на 2° иллюстрирует API.

## Высокоуровневая телеметрия и походка

```bash
python3 examples/read_high_telemetry.py --local 192.168.123.16
python3 examples/read_high_telemetry.py --capture HIGH_FRAME.bin
python3 examples/high_walk.py --local 192.168.123.16 --enable-motion
```

Пассивное чтение ожидает поток на локальном порту, который можно задать через `--port`. Для явного запроса high-level чтение принимает `--request-telemetry --enable-motion` и отправляет нейтральный HighCmd. Этот диагностический пример использует оригинальный HighState и проверяет размер и заголовок; данные не предназначены для низкоуровневой защиты.

Походка отправляет нейтральный кадр, затем непрерывно обновляет FORCE_STAND 3 с, VEL_WALK/TROT 0,2 м/с 3 с, VEL_WALK/TROT 0 м/с 2 с и FORCE_STAND 2 с. Номинальный период — 2 мс. При 0,1 м/с походка в предоставленном испытании не активировалась. Точный порог неизвестен. Скрипт воспроизводит проверенную последовательность, сам релизный скрипт испытан через loopback.

## ROS 2 Humble и RL

```bash
python3.10 -m venv --system-site-packages .venv-ros
source /opt/ros/humble/setup.bash
source .venv-ros/bin/activate
python -m pip install "https://github.com/Urika000/free-dog-unitree-safety/releases/download/v0.1.0-beta.3/free_dog_unitree_safety-0.1.0b3-cp310-cp310-linux_$(uname -m).whl"
python3 examples/ros2_humble.py CONFIG.json --telemetry-period .02
```

ROS-окружение видит системные зависимости Humble, а пакеты SDK устанавливаются в `.venv-ros`. По умолчанию нода только публикует `JointState`. Для приёма активных целей в `go1_targets` запустите с `--enable-motion` после выполнения условий запуска. Топик принимает 60 чисел `q,dq,tau,Kp,Kd`, по пять на сустав. Пример использует монотонную метку входа в callback. Чтобы учитывать возраст в межпроцессной очереди, интерфейс приложения должен передавать исходную метку создания команды.

[Шаблон RL](examples/rl_policy.py) передаёт свежий `LowState` пользовательской функции `policy`, преобразование наблюдений и 12 целей остаются за приложением. Вызов шага с `enable_motion=True` разрешает отправку. Возраст включает время inference. При `POWER_TRIPPED` приложение прекращает активное управление.

## Защита и остаточные риски

**Unitree Safety** ограничивает целевые углы через `PositionLimit` и оценивает нагрузку через `PowerProtect` с референсным фактором 9. **Адаптер** дополнительно проверяет данные и представимость команды, отправителя, CRC, порядок и свежесть телеметрии, возраст команды и блокирует активные команды после срабатывания.

1. `PowerProtect` зависит от частоты вызова. Передача на 500 Гц не доказывает достаточность защиты на других частотах.
2. `PositionLimit` ограничивает одиночные суставы. Самоколлизии остаются возможными. Геометрическая проверка ведётся отдельно.
3. `PowerProtect` реагирует на накопленные измерения. Опасное первое воздействие возможно до срабатывания.
4. Представимость в UDP-формате ничего не говорит о физической допустимости Kp, Kd и момента.
5. Реакция физического MCU на аварийную команду `mode=0` аппаратно не проверялась.
6. При срабатывании отправляется один аварийный UDP-пакет. Доставка не подтверждается.
7. При потере связи или зависании приложения SDK не гарантирует безопасной остановки. В проверенном режиме после прекращения отправки позиционное удержание исчезало. Другие режимы MCU требуют проверки.
8. Высокоуровневый транспорт не использует низкоуровневый Unitree Safety.
9. Прямой вызов оригинального UDP-транспорта обходит `send_safe()`.
10. Произвольные RL-политики участников не прошли аппаратную приёмку.

База Free-Dog SDK распространяется по MIT, оригинальная библиотека Unitree Go1 SDK — по BSD 3-Clause. Порядок вызовов защиты сопоставлен с Walk These Ways. [LICENSE](LICENSE) · [Уведомления и источники](THIRD_PARTY_NOTICES.md) · [CHANGELOG](CHANGELOG.md)
