# MLOps

Домашние задания по курсу MLOps.

## ДЗ № 1. Сервис инференса

Сервис предсказывает медианную стоимость жилья в районе Калифорнии в долларах США. Для инференса используется [готовая MLP с Hugging Face](https://huggingface.co/shalev396/california-housing/tree/3b04cdba5f8f9433bb135dfc3be2ef5c64ff5179). Данные California Housing включают 20 640 районов из переписи 1990 года. Модель подходит для учебных экспериментов, оценивать по ней современные цены нельзя.

Нейросеть содержит 44 289 обучаемых параметров. Архитектура — 11 → 256 → 128 → 64 → 1. После трёх скрытых слоёв применяется ReLU. На этапе инференса dropout отключён. Из двух моделей в репозитории автора загружается только MLP.

При сборке Docker-образа скрипт скачивает оригинальные веса Safetensors и конфигурацию из закреплённой ревизии. Средние значения и масштабы из `scaler.joblib` сохранены в [scaler.json](app/scaler.json). Контрольные суммы всех трёх файлов проверяются при загрузке. Сервис работает автономно. Для вычислений используются Python 3.12 и `math.sumprod`, для HTTP API — FastAPI и Uvicorn.

### Запуск

```bash
docker pull ghcr.io/dmamontova/mlops_hw:latest
docker run --rm --platform linux/amd64 -p 8000:8000 ghcr.io/dmamontova/mlops_hw:latest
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

Для маршрутов модели также поддерживается указание версии через /versions/1.

Вход `features` имеет тип FP32 и форму `[N, 8]`. Выход `price` имеет тип FP32 и форму `[N, 1]`. Пакет может содержать от 1 до 4096 районов. В метаданных переменный размер пакета обозначен как −1.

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

Чтобы воспроизвести порядок столбцов при обучении, сервис добавляет `AveRooms`, `AveBedrms / AveRooms` и `AveOccup`, затем стандартизирует все 11 столбцов. При `AveRooms <= 0` сервис подставляет среднее число комнат из обучающей выборки. Это расширение для произвольных числовых входов. В исходном коде автора такие значения отклоняются. Отрицательный прогноз ограничивается нулём, затем результат умножается на 100 000 для перевода в доллары.

### Пример запроса

```bash
curl -X POST http://localhost:8000/v2/models/house-price/infer \
  -H 'Content-Type: application/json' \
  -d '{"inputs":[{"name":"features","datatype":"FP32","shape":[1,8],"data":[5,30,6,1,900,2.5,37,-122]}]}'
```

Ожидаемый прогноз — 330 648,84 доллара.

### CI/CD и тестирование

GitHub Actions автоматически собирает образ, формирует SBOM, проверяет размер, запускает тесты API и нагрузочное тестирование, затем публикует образ в GHCR.

В [HTTP-тестах](tests/check_http.py) проверяются метаданные, контрольные прогнозы PyTorch, форма пакета, 250 случайных корректных запросов и 24 ошибочных случая. [Отчёт о нагрузочном тестировании](docs/load-test.md).

Для повторной проверки запущенного сервиса выполните две команды.

```bash
python3 tests/check_http.py
python3 scripts/benchmark.py
```

### Проверка модели

На 4 128 тестовых районах получены R² = 0,79472, MAE = 34 872,88 доллара и RMSE = 51 864,96 доллара. Максимальное расхождение прогнозов сервиса и PyTorch на одинаковых входах FP32 составило 0,0625 доллара. Эта величина характеризует точность воспроизведения вычислений. MAE и RMSE измеряют ошибку относительно фактических цен.

Для воспроизведения сравнения из корня проекта в отдельном окружении Python 3.12 можно выполнить команды ниже. PyTorch и NumPy используются только для этой проверки и в образы не входят. Скрипт воспроизводит разбиение данных с `random_state=42` и проверяет параметры стандартизации по 14 035 обучающим районам.

```bash
python -m pip install safetensors==0.5.3 numpy==2.3.5 torch==2.8.0
python scripts/download_model.py
python -m tests.compare_pytorch
```

## ДЗ № 2. Kubernetes

Модель и API из первого задания разворачиваются в Kubernetes. Две реплики сервиса используют общий том с файлами модели. Имя модели и путь передаются через ConfigMap. Реализованы HPA, обновление и откат версии, а также тестовая база признаков Redis.

Манифесты находятся в `k8s/`, примеры запросов — в `examples/`, параметры проверки — в `check.yaml`.

### Запуск

Нужен Kubernetes-кластер с правами администратора, StorageClass по умолчанию и Metrics Server для HPA.

```bash
kubectl auth can-i '*' '*' --all-namespaces
kubectl create namespace mlops-hw2
kubectl -n mlops-hw2 apply -f k8s/
kubectl -n mlops-hw2 wait --for=condition=complete job/model-download --timeout=180s
kubectl -n mlops-hw2 rollout status deployment/inference --timeout=300s
kubectl -n mlops-hw2 get pods,pvc,svc,hpa
kubectl -n mlops-hw2 port-forward svc/inference 8000:8000
```

В другом терминале проверьте метаданные и прогноз.

```bash
curl -fsS http://localhost:8000/v2/models/house-price
curl -fsS http://localhost:8000/v2/models/house-price/infer -H 'Content-Type: application/json' -d @examples/infer.json
```

PVC использует ReadWriteOnce, поэтому Job и реплики располагаются на одном узле. Job переносит проверенные оригинальные веса HF из образа на PVC. Сервис читает только этот том.

### Дополнительные задания

См. [инструкцию по проверке обновления, HPA и базы признаков](docs/hw2.md).

Полная проверка в отдельном пространстве имён запускается командой `bash hw2/test_cluster.sh`.
