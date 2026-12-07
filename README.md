# MLOps

Домашние задания по курсу MLOps.

## ДЗ № 1. Сервис инференса

В работе используется [модель линейной регрессии с Hugging Face](https://huggingface.co/K-B21/regresion-casas-pytorch). Она предсказывает стоимость недвижимости по площади, наличию балкона и лифта. Модель обучена на синтетических данных. Для инференса используются оригинальные веса в формате Safetensors и параметры нормализации.

Сервис реализован на FastAPI по [Open Inference Protocol V2](https://github.com/kserve/open-inference-protocol). Основные зависимости: FastAPI, Uvicorn, Safetensors.

### Запуск

Образ опубликован в GitHub Container Registry и доступен без авторизации. Размер образа для linux/amd64 в registry — 48,57 МБ.

```bash
docker pull ghcr.io/dmamontova/mlops_hw:b6876c89942c55bcc0c9fe53d557332e574bc66d
docker run --rm --platform linux/amd64 -p 8000:8000 ghcr.io/dmamontova/mlops_hw:b6876c89942c55bcc0c9fe53d557332e574bc66d
```

Имя модели — `house-price`, версия — `1`, порт — `8000`.

### API

| Метод | Эндпоинт |
|---|---|
| GET | /v2 |
| GET | /v2/health/live |
| GET | /v2/health/ready |
| GET | /v2/models/house-price |
| GET | /v2/models/house-price/ready |
| POST | /v2/models/house-price/infer |

Для маршрутов модели также поддерживается указание версии через /versions/1.

Вход — FP32 с формой [-1, 3], выход — FP32 с формой [-1, 1]. Поддерживается пакетный инференс до 4096 объектов. Формат платформы в метаданных — `python_safetensors` (собственное обозначение используемого формата и способа инференса).

Пример запроса:

```bash
curl -X POST http://localhost:8000/v2/models/house-price/infer \
  -H 'Content-Type: application/json' \
  -d '{"inputs":[{"name":"features","datatype":"FP32","shape":[1,3],"data":[80,1,0]}]}'
```

Ожидаемый прогноз — около 148,5 тыс. долларов.

### CI/CD и тестирование

GitHub Actions автоматически собирает образ, формирует SBOM, проверяет размер, запускает тесты API и нагрузочное тестирование, затем публикует образ в GHCR.

Проверены 250 случайных корректных запросов, 24 некорректных случая, пакетный инференс и работа сервиса после перезапуска. В нагрузочном тесте обработано 45 670 запросов без ошибок.

- [Успешный запуск CI/CD](https://github.com/dmamontova/mlops_hw/actions/runs/47856482947)
- [Отчёт о нагрузочном тестировании](docs/load-test.md)
- [Артефакты CI/CD и SBOM](https://github.com/dmamontova/mlops_hw/actions/runs/47856482947/artifacts/16075338411)

Для повторной проверки запущенного сервиса:

```bash
python3 tests/check_http.py
python3 scripts/benchmark.py
```
