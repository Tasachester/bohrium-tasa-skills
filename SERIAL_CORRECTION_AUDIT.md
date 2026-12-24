# Serial correction audit

**Date:** 2026-12-24
**Repository:** Bohrium-GitHub-Package-20261223
**Branch before correction commit:** final-20261224
**Pre-audit HEAD:** d46367a5b8b36b28df8f3b0c4bc9da49b1ee35e4 (Apply validated high-score skill repairs)

This audit covers the nine release directories Q1, Q2, Q3, Q5, Q6, Q7, Q8, Q9 and Q10. It does not include the untracked serial-merge-candidate/ staging directory. No Bohrium submission, reassessment, upload or push was performed.

## Official champion ledger

|题目|最高正式 attempt / 分数|保留的正式原件|SHA-256|
|---|---:|---|---|
|Q1|#160328 / 63.6667|projects/01-academic-ppt-template/rollback/submitted-160328.zip|f3c12d7d57db5a5fee627b2005897166a62142757d39912681b12b6144698e29|
|Q2|#164372 / 74.6667|projects/02-paper-to-academic-ppt/rollback/submitted-164372.zip|6f94db2f99614e7a0cff396654e8c8fffc424724850925136c02723994dfe9c7|
|Q3|#166958 / 68.0000|projects/03-academic-ppt-edit/rollback/submitted-166958.zip|5b4677910e23bc6a4ae224e06d21d8607dbfbbbda416b77c3d53190aecb7be14|
|Q5|#162858 and #179282 / 100.0000|projects/05-bilingual-figure-typesetting/rollback/submitted-162858.zip|7a257c4b310ea782e38dc9779c472eeb45566c7b300ae794b9c49e6ed20cfe92|
|Q6|#164263 / 74.7500|projects/06-series-figure-style/rollback/submitted-164263.zip|ae34320a9d72597bdc14544f7ac6a0cf54d6901de1e8c1a7f95a5ccccab0750b|
|Q7|#162942 / 71.0000|projects/07-multistep-data-analysis/rollback/submitted-162942.zip|2ed61de37e2019f36af5f6dbf81f823683530fe4592d314bf64f23c8bb8b01f5|
|Q8|#164267 / 76.6667|projects/08-research-data-visualization/rollback/submitted-164267.zip|0be4cdd14117c209bb18b9e2501e905b0150ef000e9abb0824aec665dd3ad1bf|
|Q9|#179255 / 70.0000|projects/09-statistical-analysis-interpretation/rollback/submitted-179255-arm.zip|1b0570f3bf0fddb7aeed0b1383d3e9f4fcc7c376666d8dc59828bba74a08bd0c|
|Q10|#179283 / 71.0000|projects/10-research-data-cleaning/rollback/submitted-179283-skill.zip|788a213372208581c995950c1cf57910480cea0caa464ce1b30830301c4005ca|

Q5 also has official bundle SHA cbc697e05b14532306022b4f52832ae732c47c1e788e3dad4fec7275bd9fe776 for #179282; the six Skill source files remain byte-identical to the frozen #162858 Skill set. The Q10 official record is #179283 / 71; the older queued/zero snapshot is explicitly not used.

## Current Skill comparison

|题目|当前 skill/ 文件数|比较与结论|
|---|---:|---|
|Q1|50|Compared with V11.9.2 source: 47/50 byte-identical. The only three differences are the already-present SKILL.md, SUBMISSION.md and workbook-guard template.py. Newly staged plus/session.py is exactly V11.9.2: 2,071 bytes, SHA 87f02510d0eb89767becb998ae98c1870791a722dcda2d5fc8c1089c5b903e21.|
|Q2|18|18/18 files byte-identical to #164372. No missing or extra Skill file.|
|Q3|31|31/31 files byte-identical to #166958. No missing or extra Skill file.|
|Q5|6|6/6 Skill files byte-identical to the outputs/ Skill files in the frozen #162858 archive.|
|Q6|29|The retained current package includes the verified identity-lite direction plus the existing release files. Against round9/identity-lite.zip, 7/9 reference files are exact; the two documented package descriptions differ and 20 existing files are retained. No Q6 files were changed in this correction.|
|Q7|14|14/14 files byte-identical to #162942. No missing or extra Skill file.|
|Q8|39|The retained current package includes the verified unit-logic direction plus the existing release files. Against unit-logic-v1.zip, 17/20 reference files are exact; the three documented package descriptions differ and 19 existing files are retained. No Q8 files were changed in this correction.|
|Q9|48|48/48 files byte-identical to the verified R10 database-audit candidate (SHA d8f4cea6023d87f3f553bec666e28c36bd99791b1cfac773ad9e0469b0dd2375). The public GITHUB_URL.txt is at the Q9 directory root, as required by the release layout.|
|Q10|50|Against the R12 rollback-artifact pack (SHA 2141df60f84c351c733409ff6530e4504c6a57219cb4a3ea72fc11d0e8b61094), 49/50 files are byte-identical. q10A.py has the same text but uses LF in the current tree versus CRLF in the formal/R12 archive; q10B.py is the verified R12 optimization and intentionally differs from the formal archive. No line-ending rewrite was made. All 50 expected paths are present. The CRLF-aware diff check passed.|

Q2, Q3 and Q7 Skill trees contain no R11/R12/ABCDE experiment markers or extra experiment files. Their GITHUB_URL.txt values remain the existing fixed public directory links.

## Verification executed

- In-memory Python compile: 202 present Python files under the repository compiled with UTF-8 source decoding; PASS. Deleted historical files listed by Git were not treated as present source files.
- Nine release entry smoke tests: Q1 deck.py, Q2 deck.py, Q3 deck.py, Q5 labels.py, Q6 series.py, Q7 run.py, Q8 run.py, Q9 run.py and Q10 desk.py all returned --help exit code 0; PASS.
- Q1 runtime smoke: plus/session.py imported successfully from the release directory and matched V11.9.2 byte-for-byte. office.ps1 and wps_export.ps1 both passed PowerShell AST parsing and parameter-binding -? smoke. A real COM Office export was not invoked because no test deck was supplied; this is a script/runtime-entry smoke, not a rendered-output validation.
- Package constraints: every selected Skill tree is UTF-8, each file is at most 500 KB, each tree is at most 50 files and 2 MB, and no .pyc, __pycache__, ZIP, log or JSONL file is present in a Skill tree. Counts/bytes: Q1 50/605,240; Q2 18/183,219; Q3 31/264,557; Q5 6/56,562; Q6 29/175,539; Q7 14/73,111; Q8 39/229,874; Q9 48/292,655; Q10 50/267,440.
- Secret scan: private-key blocks, cloud/API token patterns and quoted credential assignments over all selected Skill trees; PASS.
- Whitespace: git -c core.whitespace=cr-at-eol diff --check; PASS. No formal archive was rewritten.

## Gate decision

All requested correction checks passed. The only recorded caveats are the documented Q1 real-COM export not being run and Q10's pre-existing LF/CRLF representation difference; neither was silently changed. The untracked serial-merge-candidate/ directory is excluded from the correction commit.

**Commit gate: PASS.** The intended local commit contains Q1 plus/session.py, the exact formal Q2/Q3/Q7 restoration and metadata updates, and this audit report. It does not contain other题目的实验材料, caches, secrets, or the serial staging directory. No push or Bohrium submission is authorized or performed by this audit.
