# Stepan's Apps Gallery

Showcase for Štěpán Kotouč's ([Gondaria.com](https://gondaria.com/)) Windows desktop apps — static, bilingual (**EN / CS**) screenshot gallery (screenshots only, no application source code or secrets). For more info: tralalol@protonmail.com

- **Live Gallery (Cloudflare Pages):** https://stepans-apps-gallery.pages.dev/
- **Source / Backup (GitHub):** https://github.com/Gondaron/stepans-apps-gallery
- **Update Workflow:** Run `/update-gallery` (or execute `python build_gallery.py`, commit/push to GitHub, and deploy to Cloudflare Pages via `upload_cf_assets.py`).

Each app's screenshots are synced automatically from `H:\p\<app>\` (`docs/screenshots`, `store/screenshots`, `screenshots`, `store_screenshots`, or `assets/screenshots`).
Optional per-app overrides can be placed in `<app>\gallery.json` (`title`, `description_en`, `description_cs`, `captions`).
