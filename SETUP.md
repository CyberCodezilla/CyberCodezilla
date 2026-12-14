# CyberCodezilla Autonomous Profile Architecture

This repository powers an autonomous, self-hosted GitHub developer profile using Midnight Aurora SVG graphics, multi-signal repository ranking, evidence-based technology detection, and automated six-hour refreshes via GitHub Actions.

## Architecture

- `.github/workflows/profile-refresh.yml` — Runs every six hours (`23 */6 * * *`), on `workflow_dispatch`, and on pushes affecting `scripts/**`, `config/**`, `requirements.txt`, or the workflow file. Uses built-in `GITHUB_TOKEN` with `contents: write` and loop prevention.
- `scripts/github_client.py` — Resilient GitHub REST and GraphQL client with pagination, rate-limit backoff, and retry logic.
- `scripts/project_ranker.py` — Multi-signal deterministic repository ranking engine with noise/lockfile/vendor filtering, duplicate and tutorial-repo dampening, recency decay, and transparent report generation.
- `scripts/tech_detector.py` — Deep nested/monorepo evidence scanner parsing GitHub Linguist statistics, `package.json`, `requirements*.txt`, `pyproject.toml`, `go.mod`, `Cargo.toml`, `pom.xml`, `build.gradle*`, `composer.json`, Docker/Compose, Terraform, and GitHub Actions workflows across 10 categories.
- `scripts/logo_manager.py` — SVG security validator, XML ID scoper, local logo cache (`assets/logos/`), and labelled fallback icon generator.
- `scripts/render.py` — Midnight Aurora SVG generator for `hero.svg`, `project-1..6.svg`, `tools.svg`, `metrics.svg`, `activity.svg`, and `languages.svg`.
- `scripts/readme_updater.py` — Updates marker-delimited sections in `README.md` and writes transparent audit reports to `reports/`.
- `config/profile_config.json` & `config/tech_registry.json` — Declarative configuration and extensible technology registry.

## Local Execution & Testing

```powershell
python -m pip install -r requirements.txt
python -m pytest -v
```

To force a full local render against an existing snapshot or live `GITHUB_TOKEN`:

```powershell
python scripts/update.py --force
```

All generated graphics are validated before replacing any previous snapshot, ensuring failed API calls preserve the last working profile.
