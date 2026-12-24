# Release baseline and validated local enhancement

- Formal baseline: attempt #179255
- Baseline archive SHA-256: 1B0570F3BF0FDDB7AEED0B1383D3E9F4FCC7C376666D8DC59828BBA74A08BD0C
- Skill payload: outputs/ files excluding generated GITHUB_URL.txt, logs, traces, and runtime bundle
- Local enhancement: database-audit, candidate SHA-256 d8f4cea6023d87f3f553bec666e28c36bd99791b1cfac773ad9e0469b0dd2375
- Regression: 17/17 frozen cases; valid SQLite 18/18 outputs byte-identical; corrupt SQLite becomes structured partial; local proxy 20/21 to 21/21
- Platform score: no new official score; candidate retained only as a local, non-degrading enhancement
