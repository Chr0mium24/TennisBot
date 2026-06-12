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
    assert status["modelName"] == "fixture-yolo"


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
    assert started["mode"] == "video"
    assert started["fps"] == 30.0

    stopped = client.post("/vision/stop").json()
    assert stopped["mode"] == "idle"


def test_websocket_receives_status() -> None:
    app = create_app(VisionRuntime())
    client = TestClient(app)

    with client.websocket_connect("/vision/stream") as websocket:
        message = websocket.receive_json()

    assert message["type"] == "status"
    assert message["status"]["ok"] is True
