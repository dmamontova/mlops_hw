# MLOps

Домашние задания по курсу MLOps.

## ДЗ № 1. Сервис инференса

Сервис оценивает медианную стоимость жилья в выбранном районе Калифорнии. Прогноз выражен в долларах США. Для инференса используется [готовая MLP с Hugging Face](https://huggingface.co/shalev396/california-housing/tree/3b04cdba5f8f9433bb135dfc3be2ef5c64ff5179). Данные California Housing включают 20 640 районов из переписи 1990 года. Модель воспроизводит цены того времени.

Нейросеть содержит 44 289 обучаемых параметров. Архитектура — 11 → 256 → 128 → 64 → 1. После каждого скрытого слоя применяется ReLU. На этапе инференса dropout отключён. Из двух моделей в репозитории автора загружается только MLP.

При сборке Docker-образа скрипт скачивает оригинальные веса Safetensors и конфигурацию из закреплённой ревизии. Средние значения и стандартные отклонения из [scaler.joblib](https://huggingface.co/shalev396/california-housing/blob/3b04cdba5f8f9433bb135dfc3be2ef5c64ff5179/scaler.joblib) сохранены в [scaler.json](app/scaler.json). Контрольные суммы всех трёх файлов проверяются при загрузке. Сервис работает автономно. Для вычислений используются Python 3.12 и `math.sumprod`, для HTTP API — FastAPI и Uvicorn.

### Запуск

Один [образ в GHCR](https://github.com/dmamontova/mlops_hw/pkgs/container/mlops_hw) поддерживает Linux amd64 (48,78 МБ) и Linux arm64 (48,96 МБ). Для скачивания не нужна авторизация. Docker выбирает архитектуру автоматически. На Mac с Apple Silicon используется arm64. Если ранее в терминале задавали `DOCKER_DEFAULT_PLATFORM=linux/amd64`, сначала выполните `unset DOCKER_DEFAULT_PLATFORM`.

Для запуска зафиксированной версии выполните команду ниже. Тег `latest` также поддерживает обе архитектуры.

```bash
docker run --rm --name mlops-hw1 -p 127.0.0.1:8000:8000 ghcr.io/dmamontova/mlops_hw:0f8a3d4fee050f1e6470cf839856405175e916cb
```

Имя модели — `house-price`, версия — `1`, порт — `8000`.

### API

HTTP API реализует [Open Inference Protocol V2](https://github.com/kserve/open-inference-protocol).

| Метод | Эндпоинт |
|---|---|
| GET | /v2 |
| GET | /v2/health/live |
| GET | /v2/health/ready |
| GET | /v2/models/house-price |
| GET | /v2/models/house-price/ready |
| POST | /v2/models/house-price/infer |

Для маршрутов модели также поддерживается указание версии через `/versions/1`.

Тензоры `features` и `price` имеют тип FP32. Форма входа — `[N, 8]`, выхода — `[N, 1]`. Пакет может содержать от 1 до 4096 районов. В метаданных переменный размер пакета обозначен как −1.

| № | Признак | Содержание |
|---|---|---|
| 1 | MedInc | Медианный доход в десятках тысяч долларов |
| 2 | HouseAge | Медианный возраст домов в годах |
| 3 | AveRooms | Среднее число комнат на домохозяйство |
| 4 | AveBedrms | Среднее число спален на домохозяйство |
| 5 | Population | Численность населения района |
| 6 | AveOccup | Среднее число человек в домохозяйстве |
| 7 | Latitude | Широта |
| 8 | Longitude | Долгота |

Чтобы воспроизвести порядок столбцов при обучении, сервис добавляет `AveRooms`, `AveBedrms / AveRooms` и `AveOccup`, затем стандартизирует все 11 столбцов. При `AveRooms <= 0` сервис подставляет среднее число комнат из обучающей выборки. Так сервис обрабатывает числовые входы за пределами обучающей выборки. Исходная реализация отклоняет такие значения. Отрицательный прогноз ограничивается нулём, затем результат умножается на 100 000 для перевода в доллары.

### Пример запроса

```bash
curl -X POST http://localhost:8000/v2/models/house-price/infer \
  -H 'Content-Type: application/json' \
  -d '{"inputs":[{"name":"features","datatype":"FP32","shape":[1,8],"data":[5,30,6,1,900,2.5,37,-122]}]}'
```

Ожидаемый прогноз — 330 648,84 доллара.

### CI/CD и тестирование

GitHub Actions собирает и тестирует каждую версию на процессоре соответствующей архитектуры. Для каждой сборки проверяются зависимости и размер, формируется SBOM и проводится нагрузочное тестирование. После успешной проверки обеих сборок формируется общий индекс. Тег `latest` обновляется после проверки размеров и анонимного скачивания обоих образов.

[HTTP-тесты](tests/check_http.py) проверяют метаданные, контрольные прогнозы PyTorch, пакеты до 4 096 строк, 250 случайных корректных запросов и 24 ошибочных случая. В нагрузочном тесте сервис без ошибок обработал 21 213 запросов на amd64 и 28 141 на arm64.

- [Проверка ДЗ1 в GitHub Actions](https://github.com/dmamontova/mlops_hw/actions/runs/50655270697)
- [Нагрузочные тесты и время обработки пакета из 4 096 строк](docs/load-test.md)
- [SBOM и логи amd64](https://github.com/dmamontova/mlops_hw/actions/runs/50655270697/artifacts/17377947859), [SBOM и логи arm64](https://github.com/dmamontova/mlops_hw/actions/runs/50655270697/artifacts/17377502449), [манифесты и размеры](https://github.com/dmamontova/mlops_hw/actions/runs/50655270697/artifacts/17378031339)

### Локальная проверка

Запустите Docker и из корня репозитория выполните команду ниже. На компьютере нужны Python 3, Bash и curl. Скрипт определит архитектуру Docker, скачает свежий образ `latest`, создаст временный контейнер на свободном порту и проверит API с таймаутом 10 секунд. После проверки он удалит только созданный им контейнер.

```bash
bash scripts/check_local.sh
```

Чтобы проверить конкретную версию, передайте её полное имя с тегом как аргумент скрипта. Если сервис уже запущен на порту 8000, можно протестировать его напрямую и затем запустить нагрузочный тест.

```bash
python3 tests/check_http.py
python3 scripts/benchmark.py
```

### Проверка модели

На 4 128 тестовых районах получены R² = 0,79472, MAE = 34 872,88 доллара и RMSE = 51 864,96 доллара. Максимальное расхождение прогнозов сервиса и PyTorch на одинаковых входах FP32 составило 0,0625 доллара. Эта величина характеризует точность воспроизведения вычислений. MAE и RMSE измеряют ошибку относительно фактических цен.

Скрипт [compare_pytorch.py](tests/compare_pytorch.py) воспроизводит разбиение данных с `random_state=42` и проверяет параметры стандартизации по 14 035 обучающим районам. PyTorch и NumPy нужны только для этой проверки и в образы не входят. Команды для Linux выполняются из корня проекта в отдельном окружении Python 3.12.

```bash
python -m pip install safetensors==0.5.3 numpy==2.3.5
python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
python scripts/download_model.py
python -m tests.compare_pytorch
```

## ДЗ № 2. Kubernetes

Модель и API из первого задания разворачиваются в Kubernetes. Две реплики сервиса используют общий том с файлами модели. Имя модели и путь передаются через ConfigMap. Реализованы HPA, обновление и откат версии, а также тестовая база признаков Redis.

Манифесты находятся в `k8s/`, примеры запросов — в `examples/`, параметры проверки — в `check.yaml`.

### Запуск

Нужен Kubernetes-кластер с правами администратора, StorageClass по умолчанию и Metrics Server для HPA. В примере для MLP создаётся новое пространство имён. Если в кластере осталась предыдущая версия домашнего задания, её том и Job останутся без изменений.

```bash
kubectl auth can-i '*' '*' --all-namespaces
kubectl create namespace mlops-hw2-mlp
kubectl -n mlops-hw2-mlp apply -f k8s/
kubectl -n mlops-hw2-mlp wait --for=condition=complete job/model-download --timeout=180s
kubectl -n mlops-hw2-mlp rollout status deployment/inference --timeout=300s
kubectl -n mlops-hw2-mlp get pods,pvc,svc,hpa
kubectl -n mlops-hw2-mlp port-forward svc/inference 8000:8000
```

В другом терминале проверьте метаданные и прогноз.

```bash
curl -fsS http://localhost:8000/v2/models/house-price
curl -fsS http://localhost:8000/v2/models/house-price/infer -H 'Content-Type: application/json' -d @examples/infer.json
```

PVC использует режим `ReadWriteOnce`, поэтому Job и реплики располагаются на одном узле. Job копирует проверенные веса, конфигурацию и параметры нормализации из образа на PVC. Обе реплики читают файлы с этого тома.

### Дополнительные задания

[Проверка в Kind](https://github.com/dmamontova/mlops_hw/actions/runs/50651486756) подтвердила работу обеих реплик, восстановление после удаления Pod, смену имени модели, обновление и откат, чтение из Redis и масштабирование 2 → 3 → 2. Обе версии образа опубликованы для Linux amd64 и arm64.

- [Инструкция и результаты проверки ДЗ2](docs/hw2.md)
- [Логи Kubernetes и сведения об образах](https://github.com/dmamontova/mlops_hw/actions/runs/50651486756/artifacts/17376711816)

Команда `bash hw2/test_cluster.sh` создаёт отдельное пространство имён `hw2-check` и запускает полную проверку. Для повторного запуска это имя должно быть свободно.
