# ДЗ № 2. Проверка Kubernetes

Все команды выполняются в namespace mlops-hw2. В кластере должны быть StorageClass по умолчанию и работающий Metrics Server. Проверить права можно командой `kubectl auth can-i '*' '*' --all-namespaces`.

## Обновление и откат

```bash
kubectl -n mlops-hw2 set image deployment/inference inference=ghcr.io/dmamontova/mlops_hw:hw2-mlp-v2@sha256:5bf3e441ed05e37206a8b3c480b22f687f6dc7de80225a3d45ae19d462f1176d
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

Redis хранит тестовый набор признаков в ключе feature:1. Учётные данные берутся из Secret inference-db. Демонстрационные значения можно заменить перед запуском. Если Secret меняется в уже запущенном кластере, нужно перезапустить оба Deployment.

```bash
curl -fsS http://localhost:8000/v2/models/house-price/infer -H 'Content-Type: application/json' -d @examples/infer-db.json
kubectl -n mlops-hw2 exec deployment/inference-features -- sh -ec 'REDISCLI_AUTH="$DB_PASSWORD" redis-cli --user "$DB_USER" SET feature:1 "[8,30,6,1,900,2.5,37,-122]"'
curl -fsS http://localhost:8000/v2/models/house-price/infer -H 'Content-Type: application/json' -d @examples/infer-db.json
```

В запросе с параметром feature_id модель получает признаки из Redis, а не из переданного тензора. При изменении MedInc с 5 до 8 прогноз меняется с 330 648,84 до 447 336,53 доллара. Запрос без этого параметра работает как в ДЗ1.

## HPA

HPA использует CPU, целевой уровень — 50% от requests (50m), диапазон — 2–3 реплики. Для наблюдения за масштабированием запустите команду ниже.

```bash
kubectl -n mlops-hw2 get hpa inference -w
```

Нагрузка создаётся реальными inference-запросами. Для воспроизведения всех проверок в отдельном namespace есть скрипт `hw2/test_cluster.sh`. Он проверяет DNS, обе реплики, перезапуск, переименование модели, rollout/rollback, изменение признаков и масштабирование. В конце тестовый namespace остаётся для просмотра результатов. Удалить его можно командой `kubectl delete namespace hw2-check`.

Для локального запуска на Mac образы собираются под linux/amd64 и linux/arm64. HPA не работает без Metrics Server.
