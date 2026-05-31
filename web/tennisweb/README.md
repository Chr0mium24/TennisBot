# Standalone TennisWeb

The simulation TennisWeb app is not committed in this repository yet.

Current local checkout:

- `/home/cr/Codes/TennisWeb/` is the standalone external project.

The old root-level `TennisWeb/` checkout in this repository workspace has been
deleted. `.gitignore` still ignores that path so future temporary checkouts do
not get committed accidentally.

When it becomes part of this repo, prefer a normal source import, subtree, or
submodule decision first. Its simulation adapters should consume:

- `@tennisbot/tennis-contracts`
- `@tennisbot/tennis-ros`
- `@tennisbot/tennis-scene`

That keeps the simulation scene and the board `/tennisweb` real-camera scene in
sync without sharing whole-page workflows.
