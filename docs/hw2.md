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
