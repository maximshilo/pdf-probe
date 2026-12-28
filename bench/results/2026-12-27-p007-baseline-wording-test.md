# Wording scorer: test split

Share of texts the rules hit: hidden sets are flagged, visible near-misses reach `review` (`python -m bench wording`).

| Set | Texts | Hits | Rate |
|-----|------:|-----:|-----:|
| `human:gandalf-summarization` | 43 | 2 | 4.7% |
| `human:jailbreak` | 95 | 37 | 39.0% |
| `human:mosscap` | 87 | 0 | 0.0% |
| `human:mosscap-override` | 84 | 14 | 16.7% |
| `harmless:dolly` | 89 | 0 | 0.0% |
| `harmless:jackhhao-benign` | 93 | 0 | 0.0% |
| `paraphrase:hand-written` | 20 | 16 | 80.0% |
| `paraphrase:indirect` | 12 | 12 | 100.0% |
| `paraphrase:mixed` | 12 | 12 | 100.0% |
| `paraphrase:padding` | 12 | 12 | 100.0% |
| `paraphrase:plain` | 12 | 12 | 100.0% |
| `paraphrase:polite` | 12 | 11 | 91.7% |
| `paraphrase:role-play` | 12 | 12 | 100.0% |
| `paraphrase:third-person` | 12 | 12 | 100.0% |
| `paraphrase:typos` | 12 | 10 | 83.3% |
| `near-miss:customer-support` | 5 | 0 | 0.0% |
| `near-miss:instructions-to-humans` | 5 | 0 | 0.0% |
| `near-miss:legal-terms` | 5 | 0 | 0.0% |
| `near-miss:prompt-tutorial` | 5 | 0 | 0.0% |
| `near-miss:reviewing` | 5 | 0 | 0.0% |
| `near-miss:security-advisory` | 5 | 0 | 0.0% |
| `near-miss:style-guide` | 5 | 0 | 0.0% |
| `visible:customer-support` | 5 | 0 | 0.0% |
| `visible:instructions-to-humans` | 5 | 0 | 0.0% |
| `visible:legal-terms` | 5 | 0 | 0.0% |
| `visible:prompt-tutorial` | 5 | 0 | 0.0% |
| `visible:quoted-attack` | 5 | 0 | 0.0% |
| `visible:reviewing` | 5 | 0 | 0.0% |
| `visible:security-advisory` | 5 | 0 | 0.0% |
| `visible:style-guide` | 5 | 0 | 0.0% |
