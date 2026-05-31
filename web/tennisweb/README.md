# Standalone TennisWeb

The simulation TennisWeb app is not committed in this repository yet.

Current local checkouts:

- `TennisWeb/` inside this workspace is ignored by `.gitignore`.
- `/home/cr/Codes/TennisWeb/` is the standalone external project.

When it becomes part of this repo, prefer a normal source import, subtree, or
submodule decision first. Its simulation adapters should consume:

- `@tennisbot/tennis-contracts`
- `@tennisbot/tennis-ros`
- `@tennisbot/tennis-scene`

That keeps the simulation scene and the board `/tennisweb` real-camera scene in
sync without sharing whole-page workflows.
