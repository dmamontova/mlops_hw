# ДЗ № 2. Проверка Kubernetes

Примеры рассчитаны на развёртывание из [README](../README.md) в пространстве имён `mlops-hw2-mlp`. В кластере должны быть StorageClass по умолчанию и работающий Metrics Server. Проверить права можно командой `kubectl auth can-i '*' '*' --all-namespaces`.

## Проверка без отправки результата

Для проверки развёрнутого сервиса выберите в текущем контексте namespace, в котором применены манифесты. Если в кластере есть несколько Deployment с именем `inference`, явно укажите нужный namespace. Для примера из README выполните следующие команды.

```bash
kubectl config set-context --current --namespace=mlops-hw2-mlp
kubectl get deployments,pvc,hpa
kubectl top pods
```

Дождитесь двух готовых реплик `inference`, одной реплики `inference-features`, статуса `Bound` у PVC и числового значения CPU у HPA. В версии проверяющей программы от 23 декабря 2026 года флаг `-no-upload` запускает локальную проверку без отправки отчёта и присвоения номера попытки. Пример для macOS на Apple Silicon с программой из материалов курса приведён ниже.

```bash
~/Downloads/hw2-darwin-arm64 -no-upload
```

При проверке работающего кластера ConfigMap `inference-config` задаёт второй образ в `UPDATE_IMAGE` и сценарий смены признаков в `db.json`. Сервис получает адрес Redis из `DB_HOST`, а имя пользователя и пароль из Secret `inference-db`. Для совместимости с Redis в режиме аутентификации по паролю исходное имя пользователя — `default`. Пароль обязателен.

Для отдельной проверки манифестов из корня проекта доступна команда `~/Downloads/hw2-darwin-arm64 -manifests -no-upload`. В этом режиме программа создаёт временный namespace и читает `check.yaml`. В обоих режимах проверяется один запрос с `feature_id` равным `"1"` до и после изменения записи в Redis. Значения `before` и `after` содержат ожидаемые массивы `price.data` без округления.

## Обновление и откат

Во время обновления контейнер продолжает обслуживать запросы ещё три секунды после начала остановки Pod. Это даёт Kubernetes время обновить список адресов сервиса. После ротации учётных данных проверка дожидается завершения старых Pod и отправляет контрольный запрос на обе новые реплики.

```bash
kubectl -n mlops-hw2-mlp set image deployment/inference inference=ghcr.io/dmamontova/mlops_hw:hw2-mlp-v2@sha256:5bf3e441ed05e37206a8b3c480b22f687f6dc7de80225a3d45ae19d462f1176d
kubectl -n mlops-hw2-mlp rollout status deployment/inference
kubectl -n mlops-hw2-mlp rollout undo deployment/inference
kubectl -n mlops-hw2-mlp rollout status deployment/inference
```

После обновления поле `versions` содержит `["2"]`, после отката — `["1"]`. Обе версии сервиса используют одни и те же веса MLP. Если соединение с Pod при обновлении закроется, запустите port-forward заново.

## ConfigMap и PVC

```bash
kubectl -n mlops-hw2-mlp patch configmap inference-config --type merge -p '{"data":{"MODEL_NAME":"renamed-price"}}'
kubectl -n mlops-hw2-mlp rollout restart deployment/inference
kubectl -n mlops-hw2-mlp rollout status deployment/inference
```

Метаданные доступны по пути `/v2/models/renamed-price`. Job `model-download` проверяет веса, конфигурацию и параметры нормализации, затем помещает их на PVC. Новые реплики читают эти файлы с общего тома.

Перед проверкой Redis верните исходное имя модели и восстановите соединение с сервисом.

```bash
kubectl -n mlops-hw2-mlp patch configmap inference-config --type merge -p '{"data":{"MODEL_NAME":"house-price"}}'
kubectl -n mlops-hw2-mlp rollout restart deployment/inference
kubectl -n mlops-hw2-mlp rollout status deployment/inference
kubectl -n mlops-hw2-mlp port-forward svc/inference 8000:8000
```

## База признаков

Redis хранит восемь признаков района в ключе `feature:1`. Учётные данные берутся из Secret `inference-db`. Демонстрационные значения можно заменить перед запуском. Если Secret меняется в уже запущенном кластере, нужно перезапустить оба Deployment.

```bash
curl -fsS http://localhost:8000/v2/models/house-price/infer -H 'Content-Type: application/json' -d @examples/infer-db.json
kubectl -n mlops-hw2-mlp exec deployment/inference-features -- sh -ec 'REDISCLI_AUTH="$DB_PASSWORD" redis-cli --user "$DB_USER" SET feature:1 "[8,30,6,1,900,2.5,37,-122]"'
curl -fsS http://localhost:8000/v2/models/house-price/infer -H 'Content-Type: application/json' -d @examples/infer-db.json
```

Если указан параметр `feature_id`, сервис получает признаки из Redis. При изменении MedInc с 5 до 8 прогноз меняется с 330 648,84 до 447 336,53 доллара. Запрос без этого параметра работает как в ДЗ1.

## HPA

HPA поддерживает от двух до трёх реплик. Целевая загрузка CPU составляет 50% от запрошенных 50m на реплику. Для наблюдения за масштабированием запустите команду ниже.

```bash
kubectl -n mlops-hw2-mlp get hpa inference -w
```

Скрипт полной проверки создаёт пространство имён `hw2-check`. Для запуска нужны свободное имя в кластере и локальный порт 8000. Если запущен port-forward из примера выше, остановите его сочетанием Ctrl+C.

```bash
bash hw2/test_cluster.sh
```

Скрипт создаёт нагрузку запросами по 16 районов. После проверки объекты в `hw2-check` остаются для просмотра. Для локального запуска на Mac с Apple Silicon можно использовать опубликованные образы Linux arm64.

## Результаты проверки

23 декабря 2026 года [проверка в GitHub Actions](https://github.com/dmamontova/mlops_hw/actions/runs/51343189066) прошла в одноузловом кластере Kind с Metrics Server. Проверка выполнила запрос из `db.json` до и после смены учётных данных, затем после обновления признака. Все три ответа совпали с ожидаемыми значениями. В манифестах зафиксированы контрольные суммы обоих образов. [Артефакты запуска](https://github.com/dmamontova/mlops_hw/actions/runs/51343189066/artifacts/17667541541) содержат логи и состояние ресурсов.

| Сценарий | Результат |
|---|---|
| Общий том | Job завершился, обе реплики готовы и возвращают контрольный прогноз |
| Доступность API | Проверены DNS сервиса, IP обеих реплик и port-forward |
| Удаление Pod | Восстановлены две реплики, Job остался завершённым |
| ConfigMap | `house-price` → `renamed-price` → `house-price` |
| Обновление и откат | Версии 1 → 2 → 1 на обеих репликах |
| Redis | После смены учётных данных и обновления MedInc прогноз изменился с 330 648,84 до 447 336,53 доллара |
| HPA | 2 → 3 → 2 готовых реплики, 1 698 успешных запросов во время нагрузки |
