# Local Web Projects

This directory contains browser-facing tools intended for local development and
data review on a workstation.

- `app/`: Bun/TypeScript local workbench that links the workstation tools.
- `yolo-annotator/`: static frontend for the local YOLO label backend.
- `calibration-review/`: entry notes for the Charuco stereo pair review UI.
- `trajectory-viewer/`: workstation trajectory report notes.
- `tennisweb/`: Bun/TypeScript simulation TennisWeb app for local ROS/Gazebo work.

Board-hosted pages live under `board/` instead.

Start the workstation entry point from the repository root:

```sh
bun run dev:web
```

This starts two local processes:

- Vite UI at `http://127.0.0.1:5174/`
- Workbench API at `http://127.0.0.1:5175/`

The workbench can start, stop, restart, open, and tail logs for the local
simulation TennisWeb, YOLO annotator, and calibration review services. Its
`/trajectory-viewer` page also runs local YOLO trajectory jobs directly from
selected backend videos instead of requiring a pre-generated standalone HTML
file.
