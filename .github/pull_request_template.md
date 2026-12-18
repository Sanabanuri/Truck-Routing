## What and why

<!-- What does this change do, and which story does it close? Link the ticket. -->

## How it was tested

<!-- Commands run; screenshots for UI changes, including one in Urdu or Arabic (right-to-left). -->

## Checklist

- [ ] Tests added or updated; `python manage.py test routing` passes
- [ ] `ruff check .` and `ruff format --check .` pass (backend)
- [ ] `npm run lint` and `npm run build` pass (frontend)
- [ ] New settings documented in `backend/.env.example` (and the root `.env.example` if Docker uses them)
- [ ] New UI text added to all three locales (`frontend/src/i18n/locales/`), using logical CSS (`ms-`, `pe-`, `start-`) for spacing
- [ ] No secrets, API keys or personal data in code, logs, fixtures or `VITE_*` variables
- [ ] Migrations included and reversible, if models changed
- [ ] An ADR in `docs/adr/` for a significant architecture decision
