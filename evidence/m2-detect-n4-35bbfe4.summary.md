| fault | n | valid | detected | det. rate | latency s (min/median/max) | first alerts |
|---|---|---|---|---|---|---|
| db-connection-hog | 4 | 3 | 1 | 33% | 217/217/217 | ErrorBudgetBurnSlow/orders |
| db-heavy-query | 4 | 4 | 4 | 100% | 88/124/183 | LatencyBudgetBurnSlow/gateway |
| db-lock-contention | 4 | 4 | 4 | 100% | 32/40/50 | ErrorBudgetBurnFast/orders |
| db-missing-index | 4 | 4 | 4 | 100% | 34/38/66 | ErrorBudgetBurnFast/orders, ErrorBudgetBurnSlow/gateway |
| dns-mail-relay-missing | 4 | 4 | 4 | 100% | 32/36/36 | ErrorBudgetBurnFast/notifications |
| flag-new-pricing | 4 | 4 | 4 | 100% | 60/76/76 | ErrorBudgetBurnSlow/orders |
| gateway-fd-limit | 4 | 3 | 0 | 0% | - |  |
| gateway-rate-limit | 4 | 4 | 4 | 100% | 36/46/48 | ErrorBudgetBurnFast/gateway, ErrorBudgetBurnSlow/gateway |
| gateway-retry-storm | 4 | 4 | 4 | 100% | 42/44/45 | ErrorBudgetBurnFast/orders, ErrorBudgetBurnFast/payments |
| inventory-cpu-throttled | 4 | 4 | 4 | 100% | 36/40/40 | ErrorBudgetBurnFast/gateway, ErrorBudgetBurnFast/orders |
| inventory-n-plus-one | 4 | 4 | 4 | 100% | 32/36/40 | ErrorBudgetBurnFast/inventory |
| noisy-neighbor-redis | 4 | 4 | 4 | 100% | 50/54/56 | LatencyBudgetBurnFast/gateway, LatencyBudgetBurnSlow/gateway |
| notifications-memory-leak | 4 | 4 | 4 | 100% | 80/104/330 | CrashLooping/notifications |
| notifications-timeout-config | 4 | 4 | 4 | 100% | 30/34/35 | ErrorBudgetBurnFast/notifications |
| orders-bad-deploy-pricing | 4 | 4 | 4 | 100% | 40/50/54 | ErrorBudgetBurnFast/orders |
| orders-conn-leak | 4 | 3 | 3 | 100% | 44/46/46 | ErrorBudgetBurnFast/orders |
| payments-bad-provider-url | 4 | 4 | 4 | 100% | 31/32/32 | ErrorBudgetBurnFast/orders, ErrorBudgetBurnFast/payments |
| provider-cert-expired | 4 | 4 | 4 | 100% | 32/32/34 | ErrorBudgetBurnFast/orders, ErrorBudgetBurnFast/payments |
| provider-errors | 4 | 4 | 4 | 100% | 30/32/34 | ErrorBudgetBurnFast/payments, ErrorBudgetBurnFast/provider |
| provider-slow | 4 | 4 | 4 | 100% | 52/58/60 | ErrorBudgetBurnSlow/payments |
| queue-poison-message | 4 | 4 | 4 | 100% | 38/40/42 | TargetDown/worker |
| redis-memory-full | 4 | 3 | 3 | 100% | 48/108/116 | EventPublishFailing/orders |
| redis-paused | 4 | 4 | 4 | 100% | 30/34/40 | ErrorBudgetBurnFast/auth |
| worker-consumer-deadlock | 4 | 4 | 4 | 100% | 123/159/159 | QueueBacklog/worker |
| worker-disk-full | 4 | 4 | 4 | 100% | 102/151/159 | QueueBacklog/worker |
| worker-network-partition | 4 | 4 | 4 | 100% | 44/48/48 | TargetDown/worker |

Total: 104 incidents, 100 valid, 95 detected, 3 invalid (health gate), 1 errors.
