"""MotorOllama contra un servidor Ollama falso (sin red ni modelo real)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from atlas.config import cargar
from atlas.motor import MotorOllama, MotorSimulado, elegir


class _Falso(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        cuerpo = json.dumps({"models": [{"name": "atlas:latest"}]}).encode()
        self.send_response(200); self.send_header("Content-Length", str(len(cuerpo))); self.end_headers()
        self.wfile.write(cuerpo)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.send_response(200); self.end_headers()
        for pieza in ("<think>x</think>FINAL: ", "hola"):
            self.wfile.write(json.dumps({"message": {"content": pieza}, "done": False}).encode() + b"\n")
        self.wfile.write(json.dumps({"message": {"content": ""}, "done": True, "eval_count": 2, "eval_duration": 10**9}).encode() + b"\n")


def _servidor():
    srv = HTTPServer(("127.0.0.1", 0), _Falso)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_ollama_chat_y_eleccion(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    srv = _servidor()
    try:
        monkeypatch.setenv("ATLAS_OLLAMA_ENDPOINT", f"http://127.0.0.1:{srv.server_address[1]}")
        cfg = cargar()
        motor = elegir(cfg)
        assert isinstance(motor, MotorOllama) and motor.disponible()
        vistos = []
        assert motor.chat([{"role": "user", "content": "hola"}], al_token=vistos.append) == "FINAL: hola"
        assert "".join(vistos) == "FINAL: hola" or "hola" in "".join(vistos)
        assert motor.metricas["tokens"] == 2
    finally:
        srv.shutdown()


def test_sin_ollama_cae_a_simulado(tmp_path, monkeypatch):
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_OLLAMA_ENDPOINT", "http://127.0.0.1:9")
    monkeypatch.setenv("ATLAS_SERVER_BINARY", "")
    assert isinstance(elegir(cargar()), MotorSimulado)
