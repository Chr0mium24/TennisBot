import { expect, test } from "bun:test";
import { artifactPathToUrl, captureFramePreviews, classifyArtifact, summaryFacts } from "./artifacts";

test("classifies experiment result artifacts", () => {
  const payload = {
    experiment_id: "rendered_passive_mono_smoke",
    recommendation: "checkerboard.mono.opencv",
    methods: ["checkerboard.mono.opencv", "charuco.mono.opencv"],
    rankings: [{ rank: 1 }],
    failures: [],
    metrics: {
      method_rows: [
        {
          method: "checkerboard.mono.opencv",
          status: "ready",
          metrics: { validation_rms_px: 0.6 },
        },
      ],
    },
  };

  const kind = classifyArtifact(payload);
  expect(kind).toBe("experiment");
  expect(summaryFacts({ name: "result.json", kind, payload })).toContainEqual(["methods", "1"]);
});

test("classifies capture manifests", () => {
  const payload = {
    status: "ready",
    session_root: "captures/local/checkerboard_session",
    frame_count: 2,
    dry_run: true,
    target: { target_id: "checkerboard.board" },
    camera: { camera_id: "cam1" },
  };

  const kind = classifyArtifact(payload);
  expect(kind).toBe("capture");
  expect(summaryFacts({ name: "manifest.json", kind, payload })).toContainEqual(["frames", "2"]);
});

test("prepares capture frame previews for repo-root static hosting", () => {
  const payload = {
    session_root: "captures/local/checkerboard_session",
    frame_count: 1,
    frames: [
      {
        view_id: "view001",
        camera_id: "cam1",
        frame_role: "passive",
        paths: ["captures/local/checkerboard_session/cam1/view001/image.png"],
      },
    ],
  };

  expect(artifactPathToUrl("captures/local/checkerboard_session/cam1/view001/image.png")).toBe(
    "/captures/local/checkerboard_session/cam1/view001/image.png",
  );
  expect(captureFramePreviews(payload)[0]).toMatchObject({
    viewId: "view001",
    cameraId: "cam1",
    src: "/captures/local/checkerboard_session/cam1/view001/image.png",
  });
});
