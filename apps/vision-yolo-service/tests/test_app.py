from __future__ import annotations

from fastapi.testclient import TestClient

from tennis_vision_yolo.app import create_app
from tennis_vision_yolo.runtime import VisionRuntime


def test_health_and_status() -> None:
    app = create_app(VisionRuntime())
    client = TestClient(app)

    assert client.get("/health").json() == {"ok": True}
    status = client.get("/vision/status").json()
    assert status["ok"] is True
    assert status["mode"] == "idle"
    assert status["modelName"] is None


def test_config_and_start_stop() -> None:
    app = create_app(VisionRuntime())
    client = TestClient(app)

    config_response = client.post(
        "/vision/config",
        json={
            "yolo": {
                "enabled": True,
                "confidenceThreshold": 0.42,
                "iouThreshold": 0.55,
                "maxDetections": 3,
                "targetClass": "ball",
            }
        },
    )
    assert config_response.status_code == 200
    assert config_response.json()["yolo"]["targetClass"] == "ball"

    started = client.post("/vision/start").json()
    assert started["mode"] == "idle"
    assert started["fps"] is None

    stopped = client.post("/vision/stop").json()
    assert stopped["mode"] == "idle"


def test_frame_endpoint_broadcast_shape_without_model() -> None:
    app = create_app(VisionRuntime())
    client = TestClient(app)

    payload = {
        "cameraId": "wide",
        "frameId": 7,
        "timestampSec": 1.25,
        "imageWidth": 2,
        "imageHeight": 2,
        "imageDataUrl": "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2w==",
    }
    frame = client.post("/vision/frame", json=payload).json()

    assert frame["cameraId"] == "wide"
    assert frame["frameId"] == 7
    assert frame["modelName"] == "no-yolo-model"
    assert frame["detections"] == []


def test_websocket_receives_status() -> None:
    app = create_app(VisionRuntime())
    client = TestClient(app)

    with client.websocket_connect("/vision/stream") as websocket:
        message = websocket.receive_json()

    assert message["type"] == "status"
    assert message["status"]["ok"] is True
