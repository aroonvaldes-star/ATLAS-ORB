"""`atlas diagnostico`: revisa el equipo pieza por pieza y deja un reporte.

Pensado para la primera prueba en Windows: cada línea dice si algo está bien
(✔), si es un aviso (!) o si falla (✘), con una pista de cómo arreglarlo. El
reporte se guarda en la carpeta de estado para poder compartirlo.
"""

from __future__ import annotations

import datetime as dt
import platform
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error

from . import __version__
from .config import Config, cargar

BIEN, AVISO, MAL = "✔", "!", "✘"


class Reporte:
    def __init__(self) -> None:
        self.lineas: list[str] = []
        self.fallas = 0

    def __call__(self, marca: str, texto: str, pista: str = "") -> None:
        linea = f" {marca} {texto}" + (f"\n     → {pista}" if pista else "")
        self.lineas.append(linea)
        if marca == MAL:
            self.fallas += 1
        print(linea, flush=True)

    def titulo(self, texto: str) -> None:
        self.lineas.append(f"\n{texto}")
        print(f"\n{texto}", flush=True)


def _correr(args: list[str], timeout: int = 20) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace",
                              creationflags=0x08000000 if sys.platform == "win32" else 0)
    except (OSError, subprocess.TimeoutExpired):
        return None


def _puerto_libre(puerto: int) -> bool:
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", puerto))
            return True
        except OSError:
            return False


def diagnosticar(config: Config | None = None, rapido: bool = False) -> Reporte:
    config = config or cargar()
    config.rutas.crear()
    r = Reporte()
    r.titulo(f"ATLAS {__version__} · diagnóstico {dt.datetime.now():%Y-%m-%d %H:%M}")

    r.titulo("Sistema")
    r(BIEN, f"{platform.system()} {platform.release()} ({platform.version()}), {platform.machine()}")
    if sys.version_info >= (3, 11):
        r(BIEN, f"Python {platform.python_version()}")
    else:
        r(MAL, f"Python {platform.python_version()}", "ATLAS necesita Python 3.11 o más nuevo.")
    try:
        sqlite3.connect(":memory:").execute("CREATE VIRTUAL TABLE t USING fts5(x)")
        r(BIEN, "SQLite con búsqueda de texto completo (FTS5)")
    except sqlite3.OperationalError:
        r(MAL, "Tu SQLite no trae FTS5", "Instala Python desde python.org (trae FTS5).")
    r(BIEN, f"Datos en {config.rutas.datos}")

    r.titulo("Tarjeta gráfica")
    smi = shutil.which("nvidia-smi")
    if smi:
        p = _correr([smi, "--query-gpu=name,memory.total,memory.used,driver_version", "--format=csv,noheader"])
        if p and p.returncode == 0 and p.stdout.strip():
            for linea in p.stdout.strip().splitlines():
                r(BIEN, "NVIDIA: " + linea.strip())
        else:
            r(AVISO, "nvidia-smi no respondió", "Actualiza el controlador de NVIDIA.")
    else:
        r(AVISO, "No encontré nvidia-smi", "Sin controlador de NVIDIA el motor usará Vulkan o el procesador (más lento).")

    r.titulo("Motor de IA local (Ollama / llama.cpp)")
    from .motor import MotorLlama, MotorOllama, buscar_binario, buscar_mmproj, buscar_modelo, es_gguf
    from .nucleo import ACCION, sin_pensamientos
    from .personalidad import HERRAMIENTAS_DOC

    ollama = MotorOllama(config)
    ollama_ok = ollama.disponible()
    if ollama_ok:
        r(BIEN, f"Ollama activo en {ollama.endpoint} · modelo: {ollama.modelo}")
        if not rapido:
            try:
                t0 = time.monotonic()
                texto = ollama.chat(
                    [{"role": "system", "content": "Responde en español, en una sola línea, empezando con FINAL:"},
                     {"role": "user", "content": "Preséntate en una frase."}],
                    max_tokens=80,
                    temperatura=0.2,
                )
                dur = time.monotonic() - t0
                tok = ollama.metricas.get("tokens") or max(len(texto) // 4, 1)
                vel = tok / max(ollama.metricas.get("segundos") or dur, 0.01)
                r(BIEN if vel >= 8 else AVISO, f"Respuesta Ollama en {dur:.1f} s (~{vel:.0f} tokens/s)")
                salida = sin_pensamientos(
                    ollama.chat(
                        [{"role": "system", "content": HERRAMIENTAS_DOC},
                         {"role": "user", "content": "¿Cuánto es 1234 por 5678? Usa la herramienta calcular."}],
                        max_tokens=120,
                        temperatura=0.1,
                    )
                )
                r(BIEN if ACCION.match(salida) else AVISO, "Uso de herramientas (Ollama): " + salida.strip()[:120].replace("\n", " "))
            except Exception as exc:  # noqa: BLE001
                r(MAL, f"Ollama falló al responder: {exc}")

    binario = buscar_binario(config)
    modelo = buscar_modelo(config)
    mmproj = buscar_mmproj(config, modelo) if modelo else None

    if binario:
        p = _correr([str(binario), "--version"])
        version = ((p.stdout or "") + (p.stderr or "")).strip().splitlines()[-1] if p else "no respondió"
        r(BIEN if p and p.returncode == 0 else MAL, f"llama-server: {binario}", "" if p and p.returncode == 0 else
          f"No arranca ({version}). Si es la versión CUDA, falta el paquete cudart o el controlador de NVIDIA.")
    elif not ollama_ok:
        r(MAL, "No encontré ni Ollama activo ni llama-server",
          f"Prende Ollama (modelo «{config.ollama_modelo}») o ejecuta instalar.bat para bajar llama.cpp.")
    else:
        r(AVISO, "llama-server no instalado (opcional: ya usas Ollama como motor principal)")

    if modelo and es_gguf(modelo):
        r(BIEN, f"Modelo GGUF: {modelo.name} ({modelo.stat().st_size / 1e9:.2f} GB)")
    elif modelo:
        r(MAL, f"{modelo.name} no es un GGUF válido", "Vuelve a descargarlo; probablemente quedó incompleto.")
    elif not ollama_ok:
        r(MAL, "No hay modelo instalado", "Descarga el modelo en Ollama o usa: atlas modelo instalar archivo.gguf")

    if mmproj:
        r(BIEN, f"Vista: {mmproj.name} (puede ver imágenes y tu pantalla)")
    else:
        r(AVISO, "Sin proyector mmproj local", "ATLAS leerá el texto de tu pantalla con OCR (Windows.Media.Ocr o Tesseract en Linux).")
    if not ollama_ok and not _puerto_libre(int(config.endpoint.rsplit(":", 1)[-1])):
        r(AVISO, f"El puerto del motor ({config.endpoint}) está ocupado", "Si no es ATLAS, cambia «endpoint» en config.json.")

    if binario and modelo and not ollama_ok and not rapido:
        motor = MotorLlama(config)
        try:
            t0 = time.monotonic()
            motor.asegurar()
            r(BIEN, f"El motor arrancó en {time.monotonic() - t0:.1f} s")
            if motor.ajuste:
                r(BIEN if "completo" in motor.ajuste else AVISO, "Memoria de video: " + motor.ajuste,
                  "" if "completo" in motor.ajuste else "No cabe completo en la GPU: cierra juegos o programas que usen la gráfica y vuelve a abrir ATLAS.")
            t0 = time.monotonic()
            texto = motor.chat([{"role": "system", "content": "Responde en español, en una sola línea, empezando con FINAL:"},
                                {"role": "user", "content": "Preséntate en una frase."}], max_tokens=80, temperatura=0.2)
            dur = time.monotonic() - t0
            vel = motor.metricas.get("predicted_per_second") or max(len(texto) / 4, 1) / max(dur, 0.01)
            r(BIEN if vel >= 8 else AVISO, f"Primera respuesta en {dur:.1f} s (unos {vel:.0f} tokens/s)",
              "" if vel >= 8 else "Va lento: revisa que use la GPU (versión CUDA) o baja «context» en config.json.")
            r(BIEN if texto.strip().upper().startswith("FINAL") else AVISO, "Formato: " + texto.strip()[:120].replace("\n", " "),
              "" if texto.strip().upper().startswith("FINAL") else "El modelo no siguió el formato; ATLAS lo tolera, pero un modelo instruct sigue mejor las herramientas.")

            salida = sin_pensamientos(motor.chat([{"role": "system", "content": HERRAMIENTAS_DOC},
                                                  {"role": "user", "content": "¿Cuánto es 1234 por 5678? Usa la herramienta calcular."}],
                                                 max_tokens=120, temperatura=0.1))
            r(BIEN if ACCION.match(salida) else AVISO, "Uso de herramientas: " + salida.strip()[:120].replace("\n", " "),
              "" if ACCION.match(salida) else "No pidió la herramienta; prueba otro modelo instruct (ver README).")
            if smi:
                p = _correr([smi, "--query-gpu=memory.used,memory.total", "--format=csv,noheader"])
                if p and p.returncode == 0:
                    r(BIEN, "Memoria de video con el modelo cargado: " + p.stdout.strip())
        except Exception as exc:  # noqa: BLE001 - el diagnóstico reporta todo
            r(MAL, f"El motor falló: {exc}", f"Revisa {config.rutas.estado / 'llama-server.log'}")
        finally:
            motor.detener()

    tiempos = config.rutas.estado / "tiempos.log"
    if tiempos.is_file():
        r.titulo("Últimas respuestas (cuánto tardaron)")
        for linea in tiempos.read_text(encoding="utf-8", errors="replace").splitlines()[-8:]:
            r(BIEN, linea)

    r.titulo("Configuración")
    if config.archivos:
        for archivo in config.archivos:
            r(BIEN, f"Leí {archivo}")
    else:
        r(BIEN, f"Sin config.json (uso lo de fábrica). Si quieres cambiar algo: {config.rutas.config / 'config.json'}")
    for aviso in config.avisos:
        r(MAL, aviso)

    r.titulo("Cerebro grande")
    if not config.cerebro_endpoint:
        r(AVISO, "No está configurado", "Para que entienda mejor, conecta uno gratis: oracle/CEREBRO-GRATIS.md")
    else:
        from . import omniroute

        if omniroute.es_omniroute(config.cerebro_endpoint):
            if omniroute.escuchando():
                r(BIEN, "OmniRoute corriendo en 127.0.0.1:20128", "Panel con la auditoría completa: http://127.0.0.1:20128")
            elif omniroute.programa(config.rutas.datos):
                r(AVISO, "OmniRoute está instalado pero apagado", "ATLAS lo prende al abrir; si no, revisa estado\\omniroute.log")
            else:
                r(MAL, "Apunto a OmniRoute pero no está instalado", "Abre omniroute.bat en la carpeta de ATLAS.")
            if not config.cerebro_clave:
                r(AVISO, "OmniRoute sin clave de ATLAS: solo lo protege que escucha en 127.0.0.1")
    if config.cerebro_endpoint and not rapido:
        from .motor import MotorRemoto

        cerebro = MotorRemoto(config)
        try:
            t0 = time.monotonic()
            texto = cerebro.chat([{"role": "user", "content": "Responde solo: listo"}], max_tokens=300, temperatura=0)
            r(BIEN, f"{cerebro.modelo} respondió en {time.monotonic() - t0:.1f} s: {texto.strip()[:60]}"
              + (" (lo uso para todo cuando hay internet)" if config.cerebro_auto else " (solo con «piénsalo bien:»)"))
        except urllib.error.HTTPError as exc:
            pista = {401: "La clave no es válida: revisa cerebro_clave.", 503: "OmniRoute no tiene proveedores con cuota: agrega claves con omniroute.bat.", 404: "No existe ese modelo o esa dirección: revisa cerebro_api_modelo y cerebro_endpoint.",
                     429: "Se acabó el límite gratis por ahora; vuelve a intentar más tarde."}.get(exc.code, "")
            r(MAL, f"El cerebro grande respondió con error {exc.code}", pista)
        except Exception as exc:  # noqa: BLE001
            r(MAL, f"No pude usar el cerebro grande: {exc}", "Revisa cerebro_endpoint y tu internet.")

    r.titulo("Internet")
    from .internet import Internet

    net = Internet(config)
    if not config.internet:
        r(AVISO, "Internet desactivado en la configuración")
    elif net.hay_conexion():
        r(BIEN, "Hay conexión")
        try:
            ddg = net._duckduckgo("llama.cpp", 3)
            r(BIEN if ddg else AVISO, f"DuckDuckGo: {len(ddg)} resultado(s)", "" if ddg else "Se usará Wikipedia de respaldo; también puedes configurar SearXNG.")
        except Exception as exc:  # noqa: BLE001
            r(AVISO, f"DuckDuckGo falló: {exc}", "Se usará Wikipedia de respaldo.")
        try:
            wiki = net._wikipedia("Inteligencia artificial", 2)
            r(BIEN if wiki else AVISO, f"Wikipedia: {len(wiki)} resultado(s)")
        except Exception as exc:  # noqa: BLE001
            r(AVISO, f"Wikipedia falló: {exc}")
    else:
        r(AVISO, "Sin conexión a internet", "ATLAS funciona igual; solo no podrá buscar.")

    r.titulo("Voz")
    from .voz import Voz

    voz = Voz(config)
    cap = voz.capacidades()
    r(BIEN if cap["tts"] else AVISO, f"Hablar (Piper): {voz.tts_bin or 'no instalado'} · voz: {voz.tts_voz.name if voz.tts_voz else 'falta'}",
      "" if cap["tts"] else "Ejecuta instalar.bat para instalar la voz.")
    r(BIEN if cap["stt"] else AVISO, f"Oír (whisper.cpp): {voz.stt_bin or 'no instalado'} · modelo: {voz.stt_modelo.name if voz.stt_modelo else 'falta'}",
      "" if cap["stt"] else "Ejecuta instalar.bat para instalar el oído.")
    if cap["tts"] and not rapido:
        try:
            t0 = time.monotonic()
            audio = voz.sintetizar("Hola, soy ATLAS. Ya puedo hablar contigo.")
            r(BIEN, f"Síntesis de voz: {len(audio) // 1024} KB en {time.monotonic() - t0:.1f} s")
            (config.rutas.estado / "prueba-voz.wav").write_bytes(audio)
            if cap["stt"]:
                t0 = time.monotonic()
                oido = voz.transcribir(audio)
                ok = "atlas" in oido.lower() or "hola" in oido.lower()
                r(BIEN if ok else AVISO, f"Me escuché a mí misma en {time.monotonic() - t0:.1f} s: «{oido}»")
        except Exception as exc:  # noqa: BLE001
            r(MAL, f"La voz falló: {exc}")

    r.titulo("Pantalla y archivos")
    from . import pantalla

    if pantalla.ES_WINDOWS:
        try:
            cap = pantalla.capturar(320, esconder_atlas=False)
            r(BIEN, f"Captura de pantalla: {cap.ancho}x{cap.alto} · ventana en uso: {cap.ventana or 'ninguna'}")
            if not rapido and not mmproj:
                texto = pantalla.leer_texto(pantalla.capturar(1280, esconder_atlas=False))
                r(BIEN if texto else AVISO, f"OCR de Windows: {len(texto)} caracteres leídos",
                  "" if texto else "Instala el paquete de idioma español con «Reconocimiento óptico de caracteres» en Configuración → Hora e idioma.")
        except Exception as exc:  # noqa: BLE001
            r(MAL, f"No pude capturar la pantalla: {exc}")
    else:
        spec = shutil.which("spectacle")
        tess = shutil.which("tesseract")
        r(BIEN if spec else AVISO, f"Captura de pantalla (Spectacle): {spec or 'no instalado'}",
          "" if spec else "sudo dnf install spectacle")
        r(BIEN if tess else AVISO, f"OCR en Linux (Tesseract): {tess or 'no instalado'}",
          "" if tess else "sudo dnf install tesseract tesseract-langpack-spa")
        try:
            from PySide6 import QtWebEngineWidgets as _qwe  # noqa: F401
            r(BIEN, "Orbe 3D transparente de escritorio en Linux (PySide6 + QtWebEngine disponible)")
        except ImportError:
            r(AVISO, "Orbe 3D de escritorio requiere PySide6 + QtWebEngine", "sudo dnf install python3-pyside6 qt6-qtwebengine")
    from .memoria import Memoria
    from .nucleo import _variantes_carpeta
    import json as _json
    import os as _os

    mem = Memoria(config.rutas.datos / "atlas.db")
    try:
        propias = _json.loads(mem.ajuste("carpetas", "[]") or "[]")
        conocidas = [c for c in [*config.carpetas, *propias] if any(_os.path.isdir(v) for v in _variantes_carpeta(c))]
        r(BIEN, f"Carpetas que conozco: {', '.join(conocidas) or 'ninguna'} · {mem.estado()['documentos']} archivos leídos",
          "" if propias else "Dile «conoce la carpeta N:\\TU_CARPETA» para que conozca tus proyectos.")
    finally:
        mem.cerrar()

    r.titulo("Interfaz y celular")
    r(BIEN if _puerto_libre(config.web_port) else AVISO, f"Puerto del orbe {config.web_port}",
      "" if _puerto_libre(config.web_port) else "Ocupado: puede ser ATLAS ya abierta.")
    try:
        import cryptography  # noqa: F401
        r(BIEN, "Conexión cifrada con el celular disponible")
    except ImportError:
        r(AVISO, "Falta «cryptography»: la conexión con el celular no irá cifrada", "pip install cryptography")
    from .celular import ip_local
    r(BIEN, f"IP de esta PC en tu red: {ip_local()}")

    r.titulo("Resultado")
    r(BIEN if r.fallas == 0 else MAL, "Todo listo." if r.fallas == 0 else f"{r.fallas} cosa(s) por arreglar (ver ✘ arriba).")
    destino = config.rutas.estado / "diagnostico.txt"
    destino.write_text("\n".join(r.lineas), encoding="utf-8")
    print(f"\nReporte guardado en {destino}")
    return r
