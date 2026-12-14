| Setup | Runs (correct of 45) | Held-out (of 6) | Avg cost / answer | Median latency |
|---|---|---|---|---|
| Haiku 5.5, no checks | 38, 38 | 2, 2 | $0.0023 | 5.2s |
| Haiku 5.5 + data checks | 40, 43 | 5, 5 | $0.0009 | 6.8s |
| Sonnet 5.5, prompt caching, no checks | 39, 39 | 2, 3 | $0.0137 | 6.6s |
| Sonnet 5.5, prompt caching + data checks | 44, 42 | 5, 5 | $0.0144 | 8.1s |
| Reference: Sonnet 5.5, no caching, no checks (original 39 only) | 39, 37 of 39 | not run | $0.0526 | 6.0s |
