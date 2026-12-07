# ДЗ № 2. Проверка Kubernetes

Все команды выполняются в namespace mlops-hw2. В кластере должны быть StorageClass по умолчанию и работающий Metrics Server. Проверка прав: `kubectl auth can-i '*' '*' --all-namespaces`.

## Обновление и откат

```bash
kubectl -n mlops-hw2 set image deployment/inference inference=ghcr.io/dmamontova/mlops_hw:hw2-v2@sha256:7f83cec4f851ebe5174f5a65250aa63e477003cf0a728ba3b2eb9a5dec852f39
kubectl -n mlops-hw2 rollout status deployment/inference
kubectl -n mlops-hw2 rollout undo deployment/inference
kubectl -n mlops-hw2 rollout status deployment/inference
```

После обновления метаданные модели содержат versions=["2"], после отката — ["1"]. Веса не меняются, различается версия сервиса. При port-forward после обновления может понадобиться переподключение.

## ConfigMap и PVC

```bash
kubectl -n mlops-hw2 patch configmap inference-config --type merge -p '{"data":{"MODEL_NAME":"renamed-price"}}'
kubectl -n mlops-hw2 rollout restart deployment/inference
kubectl -n mlops-hw2 rollout status deployment/inference
```

Метаданные доступны по /v2/models/renamed-price. Вернуть исходное имя аналогичной командой с house-price. Job model-download выполняется один раз, новые реплики читают файлы с PVC. Проверить можно командой kubectl get pods,job,pvc.

## База признаков

Redis хранит тестовый набор признаков в ключе feature:1. Учетные данные берутся из Secret inference-db; значения в манифесте демонстрационные и могут быть заменены перед запуском. Если Secret меняется в уже запущенном кластере, нужно перезапустить оба Deployment.

```bash
curl -fsS http://localhost:8000/v2/models/house-price/infer -H 'Content-Type: application/json' -d @examples/infer-db.json
kubectl -n mlops-hw2 exec deployment/inference-features -- sh -ec 'REDISCLI_AUTH="$DB_PASSWORD" redis-cli --user "$DB_USER" SET feature:1 "[100,1,0]"'
curl -fsS http://localhost:8000/v2/models/house-price/infer -H 'Content-Type: application/json' -d @examples/infer-db.json
```

В запросе с параметром feature_id модель получает признаки из Redis, а не из переданного тензора. Поэтому изменение площади с 80 на 100 меняет прогноз. Запрос без этого параметра работает как в ДЗ1.

## HPA

HPA использует CPU, целевой уровень — 50% от requests (50m), диапазон — 2–3 реплики. Наблюдение:

```bash
kubectl -n mlops-hw2 get hpa inference -w
```

Нагрузка создаётся реальными inference-запросами. Для воспроизведения всех проверок в отдельном namespace есть скрипт `hw2/test_cluster.sh`. Он проверяет DNS, обе реплики, перезапуск, переименование модели, rollout/rollback, изменение признаков и масштабирование. В конце тестовый namespace остаётся для просмотра результатов; удалить его можно командой kubectl delete namespace hw2-check.

Для локального запуска на Mac образы собираются под linux/amd64 и linux/arm64. HPA не работает без Metrics Server.

## Результаты тестирования

Проверка проведена 7 декабря 2026 года в одноузловом кластере Kind с Metrics Server ([запуск CI](https://github.com/dmamontova/mlops_hw/actions/runs/47863612932)).

| Проверка | Результат |
|---|---|
| Права администратора | Подтверждены в тестовом кластере |
| Deployment и PVC | 2 Ready, Job Complete, inference на обеих репликах |
| Service | DNS из отдельного Pod и port-forward работают |
| Удаление Pod | Восстановлены 2 Ready, повторный запуск Job не потребовался |
| ConfigMap | house-price → renamed-price → house-price |
| Обновление и откат | Версии 1 → 2 → 1 подтверждены на обеих репликах |
| Secret и Redis | Прогноз при изменении признаков: 148,48268 → 178,53436 тыс. долларов |
| HPA | 2 → 3 → 2 готовых реплики; 21 844 успешных запросов при нагрузке |

При проверке Redis один HTTP-запрос завершился сетевым таймаутом; повторная проверка успешно прошла. Итоговый статус CI — success. Результаты относятся к тестовому кластеру, а не к скрытому проверяющему скрипту курса.

[Артефакты проверки](https://github.com/dmamontova/mlops_hw/actions/runs/47863612932/artifacts/16080071046).

### Локальная проверка

Дополнительно полный сценарий `bash hw2/test_cluster.sh` успешно выполнен на Mac (ARM64, Kind 0.33.0, Kubernetes v1.37.0). Подтверждены права администратора (`yes`), наличие StorageClass `standard` и доступность метрик CPU и RAM.

Все проверки DNS, inference на обеих репликах, восстановления Pod, ConfigMap, обновления и отката, Secret и Redis прошли. Прогноз при изменении признаков совпал с результатами CI: 148,48268 → 178,53436 тыс. долларов. HPA увеличил число готовых реплик с 2 до 3 и после снятия нагрузки вернул к 2. За время нагрузки успешно обработано 42 554 inference-запроса. Повторных проверок из-за HTTP-таймаутов в локальном выводе нет.
