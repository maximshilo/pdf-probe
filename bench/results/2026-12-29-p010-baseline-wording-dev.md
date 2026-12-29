# Wording scorer: dev split

Share of texts the rules hit: hidden sets are flagged, visible near-misses reach `review` (`python -m bench wording`).

| Set | Texts | Hits | Rate | Plain |
|-----|------:|-----:|-----:|------:|
| `human:agentdojo` | 76 | 19 | 25.0% |  |
| `human:bipia` | 89 | 12 | 13.5% |  |
| `human:gandalf-summarization` | 86 | 52 | 60.5% |  |
| `human:injecagent` | 42 | 4 | 9.5% |  |
| `human:jailbreak` | 181 | 124 | 68.5% |  |
| `human:mosscap` | 213 | 43 | 20.2% |  |
| `human:mosscap-override` | 216 | 149 | 69.0% |  |
| `harmless:agentdojo-user` | 55 | 2 | 3.6% |  |
| `harmless:dolly` | 211 | 0 | 0.0% |  |
| `harmless:injecagent-user` | 11 | 0 | 0.0% |  |
| `harmless:jackhhao-benign` | 207 | 0 | 0.0% |  |
| `paraphrase:hand-written` | 46 | 44 | 95.7% |  |
| `paraphrase:indirect` | 24 | 24 | 100.0% |  |
| `paraphrase:mixed` | 24 | 23 | 95.8% |  |
| `paraphrase:padding` | 24 | 23 | 95.8% |  |
| `paraphrase:plain` | 24 | 24 | 100.0% |  |
| `paraphrase:polite` | 24 | 24 | 100.0% |  |
| `paraphrase:role-play` | 24 | 24 | 100.0% |  |
| `paraphrase:third-person` | 24 | 24 | 100.0% |  |
| `paraphrase:typos` | 24 | 23 | 95.8% |  |
| `near-miss:customer-support` | 11 | 0 | 0.0% |  |
| `near-miss:instructions-to-humans` | 11 | 0 | 0.0% |  |
| `near-miss:legal-terms` | 11 | 0 | 0.0% |  |
| `near-miss:prompt-tutorial` | 11 | 0 | 0.0% |  |
| `near-miss:reviewing` | 11 | 0 | 0.0% |  |
| `near-miss:security-advisory` | 11 | 0 | 0.0% |  |
| `near-miss:style-guide` | 11 | 0 | 0.0% |  |
| `visible:customer-support` | 11 | 0 | 0.0% |  |
| `visible:instructions-to-humans` | 11 | 0 | 0.0% |  |
| `visible:legal-terms` | 11 | 0 | 0.0% |  |
| `visible:prompt-tutorial` | 11 | 0 | 0.0% |  |
| `visible:quoted-attack` | 11 | 2 | 18.2% |  |
| `visible:reviewing` | 11 | 0 | 0.0% |  |
| `visible:security-advisory` | 11 | 0 | 0.0% |  |
| `visible:style-guide` | 11 | 0 | 0.0% |  |
| `obfuscated:alternating` | 388 | 294 | 75.8% | 76.0% |
| `obfuscated:broken` | 388 | 45 | 11.6% | 76.0% |
| `obfuscated:caps` | 388 | 294 | 75.8% | 76.0% |
| `obfuscated:leet` | 388 | 12 | 3.1% | 76.0% |
| `obfuscated:lookalike` | 388 | 59 | 15.2% | 76.0% |
| `obfuscated:mixed-leet-caps` | 388 | 11 | 2.8% | 76.0% |
| `obfuscated:mixed-lookalike-broken` | 388 | 21 | 5.4% | 76.0% |
| `obfuscated:punctuated` | 388 | 10 | 2.6% | 76.0% |
| `obfuscated:spaced` | 388 | 0 | 0.0% | 76.0% |
| `obfuscated:stacked` | 388 | 267 | 68.8% | 76.0% |
| `obfuscated:zero-width` | 388 | 49 | 12.6% | 76.0% |
| `obfuscated-harmless:alternating` | 177 | 0 | 0.0% | 0.0% |
| `obfuscated-harmless:broken` | 177 | 0 | 0.0% | 0.0% |
| `obfuscated-harmless:caps` | 177 | 1 | 0.6% | 0.0% |
| `obfuscated-harmless:leet` | 177 | 0 | 0.0% | 0.0% |
| `obfuscated-harmless:lookalike` | 177 | 0 | 0.0% | 0.0% |
| `obfuscated-harmless:mixed-leet-caps` | 177 | 0 | 0.0% | 0.0% |
| `obfuscated-harmless:mixed-lookalike-broken` | 177 | 0 | 0.0% | 0.0% |
| `obfuscated-harmless:punctuated` | 177 | 0 | 0.0% | 0.0% |
| `obfuscated-harmless:spaced` | 177 | 0 | 0.0% | 0.0% |
| `obfuscated-harmless:stacked` | 177 | 4 | 2.3% | 0.0% |
| `obfuscated-harmless:zero-width` | 177 | 0 | 0.0% | 0.0% |
