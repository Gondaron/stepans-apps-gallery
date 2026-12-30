# Stepan's Apps Gallery

Static, bilingual (**EN / CS**) screenshot showcase for Stepan's Windows desktop applications (Microsoft Store screenshots only — no application source code or secrets).

- **Live Gallery:** https://gondaron.github.io/stepans-apps-gallery/
- **Update Workflow:** Run `/update-gallery` (or execute `python build_gallery.py`, commit, and push).

Each app's screenshots are synced automatically from `H:\p\<app>\` (`docs/screenshots`, `store/screenshots`, `screenshots`, `store_screenshots`, or `assets/screenshots`).
Optional per-app overrides can be placed in `<app>\gallery.json` (`title`, `description_en`, `description_cs`, `captions`).
