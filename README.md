# TennisWebSim

TennisWebSim is the standalone TypeScript workspace for browser simulation,
ROSBridge integration, and shared Three.js tennis scene components.

It was split out from `/home/cr/Codes/TennisBotCV` so the main project can
consume built simulation artifacts instead of owning the simulation frontend
source directly.

## Workspace Layout

```text
apps/
  tennisweb/       Full simulation and ROSBridge workbench
  board-embed/     Smaller board-facing TennisWeb shell
packages/
  tennis-contracts/
  tennis-ros/
  tennis-scene/
```

## Development

Use `bun`:

```bash
bun install
bun run typecheck
bun run build:tennisweb
bun run build:board-embed
```

Run the full simulator:

```bash
bun run dev:tennisweb
```

## Migrated Sources

- `web/tennisweb` -> `apps/tennisweb`
- `board/frontend/tennisweb` -> `apps/board-embed`
- `packages/tennis-contracts` -> `packages/tennis-contracts`
- `packages/tennis-ros` -> `packages/tennis-ros`
- `packages/tennis-scene` -> `packages/tennis-scene`

## Artifact Contract

The project should export static frontend packages for consumers:

- full simulator build from `apps/tennisweb/dist`
- board embed build from `dist/board-embed`
- a `manifest.json` recording version, build command, and source commit
