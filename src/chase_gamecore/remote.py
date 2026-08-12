"""Small standard-library JSON/HTTP adapter for cross-process experiments."""

from __future__ import annotations

from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from dataclasses import dataclass, field
import json
from threading import Lock
from typing import Any, Callable
from urllib.parse import urlparse
from uuid import uuid4

from .config import EnvConfig
from .env import ChaseGameCore, EpisodeDoneError
from .maps import MapCatalog


class SessionStore:
    def __init__(self, factory: Callable[[], ChaseGameCore]) -> None:
        self.factory = factory
        self._sessions: dict[str, _Session] = {}
        self._lock = Lock()

    def create(self, config: dict[str, Any] | None, seed: int | None) -> tuple[str, dict[str, Any]]:
        simulator = self.factory()
        observation = simulator.reset(config, seed=seed)
        session_id = uuid4().hex
        with self._lock:
            self._sessions[session_id] = _Session(simulator)
        return session_id, observation

    def get(self, session_id: str) -> "_Session":
        with self._lock:
            try:
                return self._sessions[session_id]
            except KeyError as error:
                raise KeyError(f"unknown session: {session_id}") from error

    def delete(self, session_id: str) -> None:
        with self._lock:
            session = self._sessions.pop(session_id, None)
        if session is not None:
            with session.lock:
                session.simulator.close()


@dataclass(slots=True)
class _Session:
    simulator: ChaseGameCore
    lock: Lock = field(default_factory=Lock)


def make_server(
    host: str = "127.0.0.1",
    port: int = 8080,
    *,
    config: EnvConfig | None = None,
    map_dir: str | None = None,
) -> ThreadingHTTPServer:
    base_config = config or EnvConfig()
    catalog = MapCatalog(map_dir)
    store = SessionStore(lambda: ChaseGameCore(base_config, map_catalog=catalog))

    class Handler(BaseHTTPRequestHandler):
        server_version = "ChaseGameCore/0.1"

        def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
            if self.path == "/healthz":
                self._send(200, {"status": "ok", "implementation": "independent-research-v1"})
                return
            parts = self._parts()
            if len(parts) == 3 and parts[0] == "v1" and parts[1] == "sessions":
                try:
                    session = store.get(parts[2])
                    with session.lock:
                        self._send(200, session.simulator.render_state())
                except KeyError as error:
                    self._send_error(404, error)
                return
            if len(parts) == 4 and parts[:2] == ["v1", "sessions"] and parts[3] == "replay":
                try:
                    session = store.get(parts[2])
                    with session.lock:
                        self._send(200, session.simulator.replay_document())
                except KeyError as error:
                    self._send_error(404, error)
                return
            self._send(404, {"error": "not_found", "message": "unknown endpoint"})

        def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
            try:
                body = self._read_json()
                parts = self._parts()
                if parts == ["v1", "sessions"]:
                    session_id, observation = store.create(
                        body.get("config"),
                        body.get("seed"),
                    )
                    self._send(201, {"session_id": session_id, "observation": observation})
                    return
                if len(parts) == 4 and parts[:2] == ["v1", "sessions"] and parts[3] == "step":
                    session = store.get(parts[2])
                    with session.lock:
                        reward, observation = session.simulator.step(body.get("action"))
                    self._send(200, {"reward": reward, "observation": observation})
                    return
                if len(parts) == 4 and parts[:2] == ["v1", "sessions"] and parts[3] == "reset":
                    session = store.get(parts[2])
                    with session.lock:
                        observation = session.simulator.reset(
                            body.get("config"),
                            seed=body.get("seed"),
                        )
                    self._send(200, {"observation": observation})
                    return
                self._send(404, {"error": "not_found", "message": "unknown endpoint"})
            except KeyError as error:
                self._send_error(404, error)
            except EpisodeDoneError as error:
                self._send_error(409, error)
            except (TypeError, ValueError, json.JSONDecodeError) as error:
                self._send_error(400, error)
            except Exception as error:  # pragma: no cover - defensive server boundary
                self._send_error(500, error)

        def do_DELETE(self) -> None:  # noqa: N802 - stdlib handler API
            parts = self._parts()
            if len(parts) == 3 and parts[:2] == ["v1", "sessions"]:
                store.delete(parts[2])
                self._send(200, {"status": "closed"})
                return
            self._send(404, {"error": "not_found", "message": "unknown endpoint"})

        def log_message(self, format_string: str, *args: object) -> None:
            print(f"{self.address_string()} - {format_string % args}")

        def _parts(self) -> list[str]:
            return [part for part in urlparse(self.path).path.split("/") if part]

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 <= length <= 1_048_576:
                raise ValueError("request body length must be between 0 and 1 MiB")
            if length == 0:
                return {}
            value = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(value, dict):
                raise ValueError("JSON request body must be an object")
            return value

        def _send_error(self, status: int, error: Exception) -> None:
            self._send(status, {"error": type(error).__name__, "message": str(error)})

        def _send(self, status: int, value: Any) -> None:
            data = json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer((host, int(port)), Handler)
    server.daemon_threads = True
    return server


class RemoteEnv:
    """Drop-in reset/step client for the HTTP adapter."""

    def __init__(self, base_url: str = "http://127.0.0.1:8080") -> None:
        parsed = urlparse(base_url)
        if parsed.scheme != "http" or not parsed.hostname:
            raise ValueError("base_url must be an http:// URL")
        self.host = parsed.hostname
        self.port = parsed.port or 80
        self.base_path = parsed.path.rstrip("/")
        self.session_id: str | None = None

    def reset(self, usr_conf: dict[str, Any] | None = None, *, seed: int | None = None) -> dict[str, Any]:
        if self.session_id is None:
            response = self._request("POST", "/v1/sessions", {"config": usr_conf, "seed": seed})
            self.session_id = response["session_id"]
        else:
            response = self._request(
                "POST",
                f"/v1/sessions/{self.session_id}/reset",
                {"config": usr_conf, "seed": seed},
            )
        return response["observation"]

    def step(self, action: int) -> tuple[dict[str, Any], dict[str, Any]]:
        if self.session_id is None:
            raise RuntimeError("remote environment is not initialized; call reset() first")
        response = self._request(
            "POST",
            f"/v1/sessions/{self.session_id}/step",
            {"action": action},
        )
        return response["reward"], response["observation"]

    def render_state(self) -> dict[str, Any]:
        if self.session_id is None:
            raise RuntimeError("remote environment is not initialized; call reset() first")
        return self._request("GET", f"/v1/sessions/{self.session_id}")

    def replay_document(self) -> dict[str, Any]:
        if self.session_id is None:
            raise RuntimeError("remote environment is not initialized; call reset() first")
        return self._request("GET", f"/v1/sessions/{self.session_id}/replay")

    def close(self) -> None:
        if self.session_id is not None:
            self._request("DELETE", f"/v1/sessions/{self.session_id}")
            self.session_id = None

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        connection = HTTPConnection(self.host, self.port, timeout=30)
        data = None if body is None else json.dumps(body, separators=(",", ":"))
        headers = {"Content-Type": "application/json"} if data is not None else {}
        connection.request(method, f"{self.base_path}{path}", body=data, headers=headers)
        response = connection.getresponse()
        payload = json.loads(response.read().decode("utf-8"))
        connection.close()
        if response.status >= 400:
            raise RuntimeError(f"gamecore HTTP {response.status}: {payload.get('message', payload)}")
        return payload
