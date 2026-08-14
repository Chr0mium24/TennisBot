# TennisWebSim Migration Inventory

Date: 2026-06-11

## Copied From TennisBotCV

- Full simulation app: `web/tennisweb`
- Board embed app: `board/frontend/tennisweb`
- Shared contracts: `packages/tennis-contracts`
- ROSBridge helper package: `packages/tennis-ros`
- Three.js scene package: `packages/tennis-scene`

## Import And Dependency Adjustments

- `apps/board-embed/package.json` now uses package name `@tennisbot/board-embed`.
- `apps/board-embed/package.json` local package links now point to `../../packages/*`.
- Build artifacts and `node_modules` directories were not retained.

## Not Copied

- Board camera preview/record backend
- Detector labeling/training workflows
- Camera calibration workflows
- Python trajectory report generation

## Next Cleanup In TennisBotCV

- Point `web/app` service commands at this external project or a submodule.
- Replace board TennisWeb source ownership with a built static artifact.
- Keep shared contracts in one authoritative location before deleting duplicates.
