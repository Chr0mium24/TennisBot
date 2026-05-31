# Calibration Review

The Charuco stereo pair review UI is generated and served by:

```sh
uv run python scripts/calibration/review_charuco_pairs.py --pairs-dir data/calibration/charuco_pairs
```

This remains a Python-backed local review tool because it needs direct access to
calibration image folders and accept/reject outputs.
