# Evidence snapshot — ChristopherKiokoStrathmore/NGAO

**Captured 17 October 2026 from commit `bbb1d8c098724d63f4d11e8f97c90d58efe85321`.**

PRIVATE. This folder holds verbatim copies of the team's source files, kept so that the
citations in `docs/INTEGRATION_RECORD.md` stay checkable if that repository is edited or
its history rewritten. The repository holding this folder is private.

Nothing here is edited. Each file is exactly `git show bbb1d8c:<path>` as it stood on
the date above.

| File | What it evidences |
|---|---|
| `backend_scoring_heuristics.py` | Opening docstring: the scorer calls itself a placeholder, says its probabilities are "NOT calibrated", names the trained models as "the real scorer" |
| `backend_scoring_service.py` | Line 132: the guard that steps aside for another `model_version`, commented *"e.g. Trevor's trained model or Chris's seed rows"* |
| `backend_ngao_core_settings.py` | Line 192: `NGAO_SCORER_MODEL_VERSION` defaults to `heuristic-v0-backend` |
| `docs_ARCHITECTURE.md` | The twelve-alert catalogue with each alert's claimed status; no occurrence of "seasonal" |
| `backend_README.md` | *"heuristic-v0 fallback scorer ... (Trevor's models replace it)"*, and the 158-test claim |
| `docs_SEASONAL_MODEL.md` | The seasonal model's documented purpose — included so the record is fair to it |
| `data_models_seasonal_v3_REPORT.md` | Its own test scores, including the 90% CI of 0.43–0.90 |

## SHA-256, so alteration is detectable

| SHA-256 | bytes | file |
|---|---|---|
| `48e486a73b0ca977925800128327f43d0df4295ff3f6ac81ac6f6c88b59c0888` | 19,851 | `backend_README.md` |
| `ada7beb1d877a861636038e7a8c9e69e1d8563ac00eb7d60d1a61fdaa1e1df39` | 10,901 | `backend_ngao_core_settings.py` |
| `2b8f53a2e80b784a53117e9c9f258b6e62274fce272143d2d13bd64ed7e7bb2a` | 11,606 | `backend_scoring_heuristics.py` |
| `664c5cd217fda493ab05a2dccd47333f4694fcf538bfd5e475c3fd420aaaa898` | 9,330 | `backend_scoring_service.py` |
| `654a0f67d83cb5678051734115847bbc6806e9b45d28226bd49751e7c43aac63` | 2,671 | `data_models_seasonal_v3_REPORT.md` |
| `3110cd373a29cf96f05d2b07d91894428570f1ad5e302b59f9a0b72aec2ec517` | 23,293 | `docs_ARCHITECTURE.md` |
| `6a7f984b2dbf0f117437a1f38a477065c664efcf4e4de299ea1fc37f4d219faa` | 5,554 | `docs_SEASONAL_MODEL.md` |

Recompute:

```bash
python -c "import hashlib,glob,os;[print(hashlib.sha256(open(p,'rb').read()).hexdigest(),os.path.basename(p)) for p in sorted(glob.glob('docs/evidence/*')) if os.path.isfile(p) and 'MANIFEST' not in p]"
```

Confirm against the original while that commit is still reachable:

```bash
git clone https://github.com/ChristopherKiokoStrathmore/NGAO.git theirs
cd theirs && git checkout bbb1d8c
diff backend/scoring/service.py ../docs/evidence/backend_scoring_service.py
```

## Scope

Their work, reproduced unaltered so claims about it can be verified. It asserts nothing
by itself and is not redistributed publicly.

— Trevor Anjeyo, `tvuhyah@gmail.com`
