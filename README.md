# build-interactive-roadmap

A Kimi Work skill for building validated, flowchart-style development roadmaps as standalone interactive HTML sites. It uses Archify `workflow` v2 for the diagram and adds roadmap-stage details, capability items, roadmap-item associations, deep links, resizable detail dialogs, and custom table pages.

## What it provides

- Deterministic Archify workflow validation and HTML delivery.
- Roadmap stages (`Sx`), capability items (`Sx.y`), and roadmap items (`Sx.Iy`).
- Optional associations from roadmap items to real OpenSpec Change names.
- Resizable stage-detail dialogs with separate capability-item and roadmap-item tabs.
- Dependency validation, stable deep links, empty states, and reverse-generated association tables.
- Custom pages for acceptance gates, final capabilities, or other project-specific tables.
- Browser-based visual and interaction checks, with explicit separation between automated checks and human visual review.

## devflow boundary

The vocabulary and planning hierarchy are aligned with devflow concepts, but this skill has **no devflow runtime integration**. It does not call a devflow CLI or API, create OpenSpec Changes, create tasks or slices, execute Checks, approve Reviews or checkpoints, or synchronize implementation status automatically.

A `formalChange` value is only an optional reference to a real Change name. The skill never creates that Change from a roadmap item.

## Requirements

- Python 3.10+
- Node.js 18+
- Archify CLI, supplied through `--cli`, `ARCHIFY_CLI`, `PATH`, or `ARCHIFY_HOME`
- Chrome for browser visual checks

## Quick start

Run the following commands from the skill directory. Replace the Archify and Chrome paths with paths valid in your environment.

```bash
python scripts/roadmap.py validate assets/roadmap.workflow.json --cli /path/to/archify

python scripts/roadmap.py deliver assets/roadmap.workflow.json roadmap-base.html --cli /path/to/archify

python scripts/roadmap_site.py validate assets/roadmap.site.json roadmap-base.html

python scripts/roadmap_site.py build roadmap-base.html assets/roadmap.site.json roadmap-site

python scripts/roadmap.py visual-check roadmap-site/index.html --cli /path/to/archify --chrome /path/to/chrome
```

`SKILL.md` is the authoritative workflow. Read `references/authoring.md` for the Archify workflow model and `references/site-authoring.md` for the interactive-site schema and deep-link rules.

## Repository layout

```text
SKILL.md
assets/
  roadmap.workflow.json
  roadmap.site.json
references/
  authoring.md
  site-authoring.md
scripts/
  roadmap.py
  roadmap_site.py
```

## Versioning

Use Git tags and GitHub Releases to record skill package versions. The site configuration's `formatVersion: 2` describes the JSON format and is not the repository release version.

## License

Copyright (c) 2026 Runze LI. Released under the [MIT License](LICENSE).
