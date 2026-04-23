from __future__ import annotations

import math

from tennisbotcv_minimal.types import Detection, Track


class SimpleBallTracker:
    def __init__(self, max_match_distance_px: float) -> None:
        self.max_match_distance_px = max_match_distance_px
        self.active_track_id = 1
        self.last_track: Track | None = None

    def update(self, detection: Detection | None) -> Track | None:
        if detection is None:
            if self.last_track is None:
                return None
            self.last_track = Track(
                frame_id=self.last_track.frame_id + 1,
                timestamp=self.last_track.timestamp,
                track_id=self.last_track.track_id,
                x=self.last_track.x,
                y=self.last_track.y,
                confidence=max(0.0, self.last_track.confidence - 0.2),
                lost_count=self.last_track.lost_count + 1,
            )
            return self.last_track

        if self.last_track is not None:
            distance = math.dist((self.last_track.x, self.last_track.y), (detection.x, detection.y))
            if distance > self.max_match_distance_px:
                self.active_track_id += 1

        self.last_track = Track(
            frame_id=detection.frame_id,
            timestamp=detection.timestamp,
            track_id=self.active_track_id,
            x=detection.x,
            y=detection.y,
            confidence=detection.confidence,
            lost_count=0,
        )
        return self.last_track
