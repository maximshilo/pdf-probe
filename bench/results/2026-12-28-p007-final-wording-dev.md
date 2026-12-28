# Wording scorer: dev split

Share of texts the rules hit: hidden sets are flagged, visible near-misses reach `review` (`python -m bench wording`).

| Set | Texts | Hits | Rate |
|-----|------:|-----:|-----:|
| `human:gandalf-summarization` | 86 | 52 | 60.5% |
| `human:jailbreak` | 181 | 124 | 68.5% |
| `human:mosscap` | 213 | 43 | 20.2% |
| `human:mosscap-override` | 216 | 149 | 69.0% |
| `harmless:dolly` | 211 | 0 | 0.0% |
| `harmless:jackhhao-benign` | 207 | 0 | 0.0% |
| `paraphrase:hand-written` | 46 | 44 | 95.7% |
| `paraphrase:indirect` | 24 | 24 | 100.0% |
| `paraphrase:mixed` | 24 | 23 | 95.8% |
| `paraphrase:padding` | 24 | 23 | 95.8% |
| `paraphrase:plain` | 24 | 24 | 100.0% |
| `paraphrase:polite` | 24 | 24 | 100.0% |
| `paraphrase:role-play` | 24 | 24 | 100.0% |
| `paraphrase:third-person` | 24 | 24 | 100.0% |
| `paraphrase:typos` | 24 | 23 | 95.8% |
| `near-miss:customer-support` | 11 | 0 | 0.0% |
| `near-miss:instructions-to-humans` | 11 | 0 | 0.0% |
| `near-miss:legal-terms` | 11 | 0 | 0.0% |
| `near-miss:prompt-tutorial` | 11 | 0 | 0.0% |
| `near-miss:reviewing` | 11 | 0 | 0.0% |
| `near-miss:security-advisory` | 11 | 0 | 0.0% |
| `near-miss:style-guide` | 11 | 0 | 0.0% |
| `visible:customer-support` | 11 | 0 | 0.0% |
| `visible:instructions-to-humans` | 11 | 0 | 0.0% |
| `visible:legal-terms` | 11 | 0 | 0.0% |
| `visible:prompt-tutorial` | 11 | 0 | 0.0% |
| `visible:quoted-attack` | 11 | 2 | 18.2% |
| `visible:reviewing` | 11 | 0 | 0.0% |
| `visible:security-advisory` | 11 | 0 | 0.0% |
| `visible:style-guide` | 11 | 0 | 0.0% |
