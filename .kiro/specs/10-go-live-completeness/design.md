# Design — 10 Go-Live Completeness Gate
- `backend/apps/payments/feature_registry.py` exports the catalogue; `frontend/src/lib/featureRegistry.ts` is generated from the API at build time.
- Test `backend/apps/core/tests/test_feature_registry_complete.py`: loads URL resolver + a JSON route list exported from `App.tsx` (`npm run export-routes`) and asserts each maps to a catalogue key or `public_always`.
- Test `test_no_stubs_in_production_paths.py`: AST scan of `backend/apps/**` (excluding tests, migrations, abstract bases) for `raise NotImplementedError`, `Mock`, "coming soon", hard-coded fixture returns; frontend grep for "coming soon"/"قريبا" and `TODO` in `src/` (excluding tests).
- Startup check in `apps/core/apps.py` `ready()`: in production, refuse mock payment providers and missing `FIELD_ENCRYPTION_KEY`.
