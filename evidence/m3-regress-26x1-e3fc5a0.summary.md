| fault | n | valid | detected | det. rate | latency s (min/median/max) | first alerts |
|---|---|---|---|---|---|---|
| db-connection-hog | 1 | 1 | 1 | 100% | 235/235/235 | ErrorBudgetBurnSlow/orders |
| db-heavy-query | 1 | 1 | 0 | 0% | - |  |
| db-lock-contention | 1 | 1 | 1 | 100% | 38/38/38 | ErrorBudgetBurnFast/orders |
| db-missing-index | 1 | 1 | 1 | 100% | 36/36/36 | ErrorBudgetBurnFast/orders |
| dns-mail-relay-missing | 1 | 1 | 1 | 100% | 40/40/40 | ErrorBudgetBurnFast/notifications |
| flag-new-pricing | 1 | 1 | 1 | 100% | 73/73/73 | ErrorBudgetBurnSlow/orders |
| gateway-fd-limit | 1 | 1 | 1 | 100% | 30/30/30 | EdgeAvailabilityBurnFast/gateway |
| gateway-rate-limit | 1 | 1 | 1 | 100% | 54/54/54 | ErrorBudgetBurnSlow/gateway |
| gateway-retry-storm | 1 | 1 | 1 | 100% | 49/49/49 | ErrorBudgetBurnSlow/orders |
| inventory-cpu-throttled | 1 | 1 | 1 | 100% | 40/40/40 | ErrorBudgetBurnFast/orders |
| inventory-n-plus-one | 1 | 1 | 1 | 100% | 34/34/34 | ErrorBudgetBurnFast/inventory |
| noisy-neighbor-redis | 1 | 1 | 1 | 100% | 52/52/52 | LatencyBudgetBurnSlow/gateway |
| notifications-memory-leak | 1 | 1 | 1 | 100% | 165/165/165 | CrashLooping/notifications |
| notifications-timeout-config | 1 | 1 | 1 | 100% | 31/31/31 | ErrorBudgetBurnFast/notifications |
| orders-bad-deploy-pricing | 1 | 1 | 1 | 100% | 49/49/49 | ErrorBudgetBurnSlow/orders |
| orders-conn-leak | 1 | 1 | 1 | 100% | 36/36/36 | ErrorBudgetBurnFast/orders |
| payments-bad-provider-url | 1 | 1 | 1 | 100% | 33/33/33 | ErrorBudgetBurnFast/orders |
| provider-cert-expired | 1 | 1 | 1 | 100% | 30/30/30 | ErrorBudgetBurnFast/payments |
| provider-errors | 1 | 1 | 1 | 100% | 40/40/40 | ErrorBudgetBurnFast/orders |
| provider-slow | 1 | 1 | 1 | 100% | 53/53/53 | EdgeAvailabilityBurnSlow/gateway |
| queue-poison-message | 1 | 1 | 1 | 100% | 42/42/42 | TargetDown/worker |
| redis-memory-full | 1 | 1 | 1 | 100% | 54/54/54 | EventPublishFailing/orders |
| redis-paused | 1 | 1 | 1 | 100% | 34/34/34 | ErrorBudgetBurnFast/auth |
| worker-consumer-deadlock | 1 | 1 | 1 | 100% | 108/108/108 | QueueBacklog/worker |
| worker-disk-full | 1 | 1 | 1 | 100% | 122/122/122 | QueueBacklog/worker |
| worker-network-partition | 1 | 1 | 1 | 100% | 46/46/46 | TargetDown/worker |

Total: 26 incidents, 26 valid, 25 detected, 0 invalid (health gate), 0 errors.
