# MetaRCA-lite on Cloud-OpsBench (Online Boutique)

- Incidents with metric anomalies (MetaRCA is metrics-only): **14 of 60**
- Learned from 4 dev incidents; 91 of 274 candidate meta-edges changed belief
- Evaluated on **10 held-out test incidents**

| Approach (test) | Correct component @1 |
|---|---|
| MetaRCA-lite | 1/10 |
| MetaRCA-lite @3 | 5/10 |
| ProofOps | 5/10 |
| Hybrid: ProofOps top 3 re-ranked by MetaRCA-lite | 1/10 |

| Case | Split | Category | Root cause | Truth | MetaRCA-lite | top metric | ProofOps | Hybrid |
|---|---|---|---|---|---|---|---|---|
| C09 | dev | performance | pod_cpu_overload | app/shippingservice | node/worker-02 | tcp_retans | app/shippingservice | node/worker-02 |
| C10 | dev | performance | pod_network_delay | app/recommendationservice | node/worker-01 | tcp_retans | app/productcatalogservice | node/worker-01 |
| C16 | dev | codedefect | code_wrong_argument_order | app/frontend | app/adservice | cpu_cfs | app/frontend | app/frontend |
| C25 | dev | codedefect | code_wrong_return | app/frontend | app/recommendationservice | cpu | app/frontend | app/frontend |
| C15 | test | codedefect | code_busy_loop | app/frontend | app/productcatalogservice | cpu | app/frontend | app/productcatalogservice |
| C17 | test | codedefect | code_excessive_file_writes | app/checkoutservice | app/frontend | rps | app/checkoutservice | app/frontend |
| C18 | test | codedefect | code_missing_parameter | app/checkoutservice | app/currencyservice | cpu | app/checkoutservice | app/frontend |
| C19 | test | codedefect | code_excessive_file_writes | app/shippingservice | app/productcatalogservice | cpu | app/shippingservice | app/frontend |
| C20 | test | codedefect | code_missing_parameter | app/checkoutservice | app/frontend | rps | app/frontend | app/frontend |
| C21 | test | codedefect | code_busy_loop | app/shippingservice | app/shippingservice | cpu | app/shippingservice | app/shippingservice |
| C22 | test | codedefect | code_memory_leak | app/productcatalogservice | app/frontend | rps | app/frontend | app/frontend |
| C23 | test | codedefect | code_missing_parameter | app/checkoutservice | app/productcatalogservice | cpu | app/paymentservice | app/frontend |
| C24 | test | codedefect | code_wrong_return | app/productcatalogservice | app/adservice | cpu | app/frontend | app/recommendationservice |
| C30 | test | performance | pod_cpu_overload | app/productcatalogservice | node/worker-01 | tcp_retans | node/worker-02 | node/worker-01 |

## Strongest learned meta-edges (type-level causal knowledge)

| Pattern | Cause | Effect | Belief |
|---|---|---|---|
| Invoke | Microservice.cpu_cfs | Microservice.p95latency | 0.77 |
| Invoke | Microservice.mem | Microservice.p95latency | 0.75 |
| Invoke | Microservice.cpu | Microservice.p95latency | 0.75 |
| Invoke | Microservice.p95latency | Microservice.p95latency | 0.74 |
| Self | Microservice.network_transmit | Microservice.network_receive | 0.70 |
| Invoke | Microservice.p90latency | Microservice.p50latency | 0.69 |
| Invoke | Microservice.p90latency | Microservice.p90latency | 0.67 |
| Self | Microservice.network_receive | Microservice.network_transmit | 0.66 |
| Invoke | Microservice.cpu | Microservice.cpu_cfs | 0.66 |
| Invoke | Microservice.rps | Microservice.rps | 0.63 |
| Invoke | Microservice.mem | Microservice.cpu_cfs | 0.63 |
| Invoke | Microservice.cpu_cfs | Microservice.p90latency | 0.63 |
