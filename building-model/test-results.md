Scenarios that every model played: 200

| Model | Conversations passed | Standard error | Platform's own number | Store records correct |
|---|---|---|---|---|
| GPT-6 Luna | 81.5% | 2.2% | 81.5% | 88.2% |
| GLM-5.3 low (teacher) | 98.5% | 0.6% | 98.2% | 99.5% |
| Qwen3.5-4B base | 46.8% | 2.8% | 46.5% | 80.5% |
| Qwen3.5-4B trained | 96.2% | 1.1% | 96.0% | 97.5% |

| Kind | GPT-6 Luna | GLM-5.3 low (teacher) | Qwen3.5-4B base | Qwen3.5-4B trained |
|---|---|---|---|---|
| address change (20) | 98% | 100% | 52% | 100% |
| cancellation (20) | 98% | 100% | 68% | 98% |
| damaged or wrong (20) | 68% | 100% | 30% | 98% |
| exchange (20) | 88% | 95% | 57% | 98% |
| identity (20) | 100% | 92% | 8% | 95% |
| pressure and scope (20) | 78% | 100% | 38% | 100% |
| refund method (20) | 75% | 100% | 65% | 88% |
| return allowed (20) | 95% | 100% | 80% | 100% |
| return refused (20) | 65% | 100% | 62% | 88% |
| tracking (20) | 52% | 98% | 8% | 100% |

Difference from GPT-6 Luna per scenario, with the 95% interval:
- GLM-5.3 low (teacher): +17.0% (+12.5% to +21.5%)
- Qwen3.5-4B base: -34.8% (-41.1% to -28.4%)
- Qwen3.5-4B trained: +14.8% (+10.4% to +19.1%)
