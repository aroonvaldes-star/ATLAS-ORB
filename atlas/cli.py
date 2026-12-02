"""Línea de órdenes de ATLAS (`atlas …` o `python -m atlas …`)."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import threading
import webbrowser
from pathlib import Path

from . import __version__, politica
from .config import cargar


def proceso_elevado() -> bool:
    if sys.platform == "win32":
        try:
            import ctypes

            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except (OSError, AttributeError):
            return False
    import os

    return hasattr(os, "geteuid") and os.geteuid() == 0 and not os.environ.get("ATLAS_PERMITIR_ROOT")


def _atlas():
    from .nucleo import Atlas

    return Atlas(cargar())


def abrir_ventana(url: str) -> None:
    """Abre el orbe en su propia ventana (Edge en modo app en Windows); si no, en el navegador."""
    if sys.platform == "win32":
        import os
        import subprocess

        for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", ""), os.environ.get("LOCALAPPDATA", "")):
            edge = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if base and edge.is_file():
                perfil = cargar().rutas.estado / "ventana"
                subprocess.Popen([str(edge), f"--app={url}", "--window-size=1100,760", f"--user-data-dir={perfil}",
                                  "--no-first-run", "--autoplay-policy=no-user-gesture-required"])
                return
    webbrowser.open(url)


def atlas_ya_corre(puerto: int) -> bool:
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/", timeout=1.5) as r:
            return b"atlas-token" in r.read(4096)
    except OSError:
        return False


def cmd_servidor(a) -> int:
    from .servidor import crear_servidor

    puerto_pedido = a.puerto if a.puerto is not None else cargar().web_port
    if puerto_pedido and atlas_ya_corre(puerto_pedido):
        # Ya está abierta (por ejemplo, otro clic en el acceso directo): solo mostramos su ventana.
        if a.abrir:
            abrir_ventana(f"http://127.0.0.1:{puerto_pedido}/")
        return 0
    atlas = _atlas()
    try:
        servidor = crear_servidor(atlas, a.puerto)
    except OSError as exc:
        print(f"No pude abrir el puerto {puerto_pedido}: {exc}. ¿Otra app lo usa? Cambia web_port en config.json.", file=sys.stderr)
        atlas.cerrar()
        return 4
    puerto = servidor.server_address[1]
    atlas.config.rutas.estado.mkdir(parents=True, exist_ok=True)
    (atlas.config.rutas.estado / "puerto").write_text(str(puerto), encoding="utf-8")
    atlas.arrancar_fondo()
    celular: dict = {}

    def iniciar_celular() -> str | None:
        if "url" not in celular:
            from .celular import ip_local

            try:
                srv = crear_servidor(atlas, celular=True)
            except OSError:
                return None
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            esquema = "https" if getattr(srv, "https", False) else "http"
            celular["url"] = f"{esquema}://{ip_local()}:{srv.server_address[1]}/"
        return celular["url"]

    atlas.iniciar_celular = iniciar_celular
    if atlas.config.celular:
        try:
            print(f"Celular: {iniciar_celular()}")
        except RuntimeError as exc:
            print(f"Celular: no disponible. {exc}")
    url = f"http://127.0.0.1:{puerto}/"
    print(f"ATLAS {__version__} escuchando en {url} (motor: {atlas.motor.nombre}, modelo: {atlas.motor.modelo or 'ninguno'})")
    if a.abrir:
        threading.Timer(0.8, lambda: abrir_ventana(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        atlas.cerrar()
    return 0


def cmd_orbe(a) -> int:
    """Abre o controla el Orbe 3D transparente flotando sobre todo el escritorio."""
    if getattr(a, "ventana", False) or sys.platform == "win32":
        a.abrir = True
        return cmd_servidor(a)

    from .escritorio_linux import ejecutar_escritorio, enviar_accion_escritorio, ruta_socket_control

    if getattr(a, "salir", False):
        if enviar_accion_escritorio("salir"):
            print("Orbe de escritorio cerrado.")
            return 0
        print("El orbe de escritorio no estaba abierto.")
        return 0
    if getattr(a, "esconder", False):
        if enviar_accion_escritorio("alternar_orbe"):
            return 0
    if getattr(a, "libre", False):
        if enviar_accion_escritorio("vuelo_libre"):
            return 0
    if getattr(a, "escribir", False):
        if enviar_accion_escritorio("alternar_barra"):
            return 0

    if getattr(a, "foreground", False):
        return ejecutar_escritorio(getattr(a, "puerto", None))

    # Si ya está corriendo en el escritorio, abre/cierra su barra para escribir
    if enviar_accion_escritorio("alternar_barra"):
        print("Orbe activo: alternando barra de escritura.")
        return 0

    import subprocess
    import time

    cfg = cargar()
    cfg.rutas.crear()
    log_path = cfg.rutas.estado / "escritorio.log"
    cmd = [sys.executable, "-m", "atlas", "orbe", "--foreground"]
    if getattr(a, "puerto", None):
        cmd += ["--puerto", str(a.puerto)]

    with open(log_path, "ab") as log_f:
        subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=log_f,
            stderr=log_f,
            start_new_session=True,
        )

    sock = ruta_socket_control()
    for _ in range(50):
        if sock.exists() and enviar_accion_escritorio("ping"):
            print("✔ Orbe 3D de ATLAS flotando en tu escritorio (clic en el orbe o en el icono junto al reloj para hablarle).")
            return 0
        time.sleep(0.15)

    print(f"Arrancando Orbe de ATLAS en segundo plano (registro en {log_path}).")
    return 0


def _imprimir_eventos(atlas) -> None:
    q = atlas.bus.suscribir()

    def bucle():
        while True:
            e = q.get()
            if e["tipo"] == "herramienta":
                print(f"\n  · {e['nombre']} {e['args']}", flush=True)
            elif e["tipo"] == "confirmacion":
                print(f"\n  ⚠ Necesito tu confirmación: {e['descripcion']}\n    Escribe: confirmar {e['codigo']}", flush=True)
            elif e["tipo"] == "aprendi":
                print(f"  (aprendí: {'; '.join(e['recuerdos'])})", flush=True)
            elif e["tipo"] == "reinicio":
                print("\n  · no lo sé de memoria, voy a buscarlo…", flush=True)
    threading.Thread(target=bucle, daemon=True).start()


def cmd_chat(a) -> int:
    atlas = _atlas()
    _imprimir_eventos(atlas)
    print(f"ATLAS {__version__}. Escribe «salir» para terminar.\n")
    try:
        while True:
            try:
                texto = input("tú › ").strip()
            except EOFError:
                break
            if texto.lower() in {"salir", "exit", "quit"}:
                break
            if texto:
                respuesta = atlas.procesar(texto)
                print("atlas › " + respuesta + "\n")
    finally:
        atlas.cerrar()
    return 0


def cmd_preguntar(a) -> int:
    atlas = _atlas()
    print(atlas.procesar(" ".join(a.texto)))
    atlas.cerrar()
    return 0


def cmd_yo(a) -> int:
    atlas = _atlas()
    if a.accion == "olvidar":
        print(f"Olvidé {atlas.memoria.olvidar(' '.join(a.tema))} recuerdo(s).")
    else:
        print(atlas.que_se_de_ti())
    return 0


def cmd_memoria(a) -> int:
    atlas = _atlas()
    if a.accion == "indexar":
        r = atlas.memoria.indexar(a.rutas, revisar=politica.revisar_ruta, max_bytes=atlas.config.max_file_bytes)
        print(f"Indexé {r['indexados']} archivo(s); omití {r['omitidos']}.")
    elif a.accion == "buscar":
        for d in atlas.memoria.buscar_documentos(" ".join(a.rutas)):
            print(f"{d['ruta']}\n   {d['fragmento']}\n")
    else:
        for k, v in atlas.memoria.estado().items():
            print(f"{k}: {v}")
    return 0


def cmd_web(a) -> int:
    from .internet import Internet

    net = Internet(cargar())
    if a.accion == "buscar":
        for i, r in enumerate(net.buscar(" ".join(a.texto)), 1):
            print(f"[{i}] {r.titulo}\n    {r.url}\n    {r.fragmento}\n")
    else:
        p = net.leer(a.texto[0])
        print(f"{p['titulo']}\n{p['url']}\n\n{p['texto'][:4000]}")
    return 0


def cmd_orden(a) -> int:
    orden = " ".join(a.orden)
    d = politica.clasificar(orden)
    print(f"{d.nivel}: {d.motivo}")
    if d.nivel == politica.PROHIBIDO:
        return 2
    if d.nivel == politica.CONFIRMAR:
        if input("¿Ejecutar? escribe «si»: ").strip().lower() not in {"si", "sí"}:
            return 1
    r = politica.ejecutar(d, a.carpeta, cargar().command_timeout)
    print(r["salida"])
    return 0 if r["ok"] else 1


def cmd_modelo(a) -> int:
    from .motor import buscar_modelo, es_gguf

    config = cargar()
    config.rutas.crear()
    if a.accion == "listar":
        modelos = sorted(config.rutas.modelos.glob("*.gguf"))
        for m in modelos:
            print(f"{m.name}  {m.stat().st_size / 1e9:.2f} GB")
        print(f"En uso: {(buscar_modelo(config) or Path('ninguno')).name}" if modelos else "No hay modelos instalados.")
        return 0
    origen = Path(a.archivo)
    if not es_gguf(origen):
        print("Ese archivo no es un modelo GGUF.")
        return 2
    if a.sha256:
        h = hashlib.sha256()
        with open(origen, "rb") as f:
            for bloque in iter(lambda: f.read(1 << 20), b""):
                h.update(bloque)
        if h.hexdigest().lower() != a.sha256.lower():
            print("El SHA256 no coincide; no lo instalo.")
            return 2
    destino = config.rutas.modelos / origen.name
    shutil.copy2(origen, destino)
    print(f"Modelo instalado en {destino}")
    return 0


def cmd_estado(a) -> int:
    atlas = _atlas()
    print(atlas.presentarme())
    for k, v in atlas.estado()["voz"].items():
        print(f"voz {k}: {'lista' if v else 'falta instalar'}")
    return 0


def cmd_diagnostico(a) -> int:
    from .diagnostico import diagnosticar

    return 0 if diagnosticar(rapido=a.rapido).fallas == 0 else 1


def cmd_skills(a) -> int:
    from .skills import Skills

    config = cargar()
    skills = Skills.desde_config(config)
    skills.preparar()
    if a.nombre == "bajar":
        from .skills import bajar_anthropic, descargadas

        print("Bajando las skills de github.com/anthropics/skills…")
        try:
            r = bajar_anthropic(descargadas(config))
        except (OSError, ValueError) as exc:
            print(f"No pude bajarlas: {exc}", file=sys.stderr)
            return 1
        print(f"Instalé {len(r['instaladas'])} en {r['carpeta']}: {', '.join(r['instaladas'])}")
        for nombre, motivo in r["omitidas"].items():
            print(f"  No instalé {nombre}: {motivo}")
        return 0
    if a.nombre:
        print(skills.leer(a.nombre, max_chars=100_000))
        return 0
    print(skills.resumen())
    print("\nCarpetas donde busco:")
    for c in skills.carpetas:
        print(f"  {'[x]' if c.is_dir() else '[ ]'} {c}")
    return 0


def cmd_nota(a) -> int:
    atlas = _atlas()
    print(atlas.herramientas.usar("nota", {"texto": " ".join(a.texto)}).texto)
    return 0


def cmd_tarea(a) -> int:
    atlas = _atlas()
    print(atlas.herramientas.usar("tarea", {"texto": " ".join(a.texto), "fecha": a.fecha}).texto)
    return 0


def cmd_tareas(a) -> int:
    atlas = _atlas()
    for t in atlas.memoria.tareas():
        print(f"#{t['id']} {t['fecha'] or '          '} {t['texto']}")
    return 0


def cmd_hecho(a) -> int:
    atlas = _atlas()
    print("Hecho." if atlas.memoria.completar(a.id) else "No encontré esa tarea.")
    return 0


def main(argv: list[str] | None = None) -> int:
    if sys.platform == "win32":
        for flujo in (sys.stdout, sys.stderr):
            try:
                flujo.reconfigure(encoding="utf-8")
            except (AttributeError, ValueError):
                pass
    p = argparse.ArgumentParser(prog="atlas", description="ATLAS, tu asistente local.")
    p.add_argument("--version", action="version", version=f"ATLAS {__version__}")
    sub = p.add_subparsers(dest="cmd")

    s = sub.add_parser("orbe", aliases=["escritorio"], help="abre el orbe 3D transparente flotando sobre todo el escritorio")
    s.add_argument("--puerto", type=int)
    s.add_argument("--foreground", action="store_true", help="mantiene el proceso unido a esta terminal")
    s.add_argument("--ventana", action="store_true", help="abre en ventana de navegador en vez de superpuesto al escritorio")
    s.add_argument("--escribir", action="store_true", help="abre o cierra la barra flotante para escribirle")
    s.add_argument("--esconder", action="store_true", help="esconde o vuelve a mostrar el orbe")
    s.add_argument("--libre", action="store_true", help="suelta el orbe para que vuelva a flotar libre por las pantallas")
    s.add_argument("--salir", action="store_true", help="cierra el orbe de escritorio")
    s.set_defaults(f=cmd_orbe)

    s = sub.add_parser("servidor", help="arranca el núcleo y la interfaz del orbe")
    s.add_argument("--puerto", type=int)
    s.add_argument("--abrir", action="store_true", help="abre el orbe en el navegador")
    s.set_defaults(f=cmd_servidor)
    sub.add_parser("chat", help="conversación en la terminal").set_defaults(f=cmd_chat)
    s = sub.add_parser("preguntar")
    s.add_argument("texto", nargs="+")
    s.set_defaults(f=cmd_preguntar)
    s = sub.add_parser("yo", help="lo que ATLAS sabe de ti")
    s.add_argument("accion", nargs="?", choices=["ver", "olvidar"], default="ver")
    s.add_argument("tema", nargs="*")
    s.set_defaults(f=cmd_yo)
    s = sub.add_parser("memoria")
    s.add_argument("accion", choices=["indexar", "buscar", "estado"])
    s.add_argument("rutas", nargs="*")
    s.set_defaults(f=cmd_memoria)
    s = sub.add_parser("web")
    s.add_argument("accion", choices=["buscar", "leer"])
    s.add_argument("texto", nargs="+")
    s.set_defaults(f=cmd_web)
    s = sub.add_parser("orden")
    s.add_argument("orden", nargs="+")
    s.add_argument("--carpeta")
    s.set_defaults(f=cmd_orden)
    s = sub.add_parser("modelo")
    s.add_argument("accion", choices=["listar", "instalar"])
    s.add_argument("archivo", nargs="?")
    s.add_argument("--sha256")
    s.set_defaults(f=cmd_modelo)
    sub.add_parser("estado").set_defaults(f=cmd_estado)
    s = sub.add_parser("diagnostico", help="revisa el equipo y deja un reporte")
    s.add_argument("--rapido", action="store_true", help="sin probar el modelo ni la voz")
    s.set_defaults(f=cmd_diagnostico)
    s = sub.add_parser("skills", help="las skills que tiene ATLAS (carpetas con SKILL.md)")
    s.add_argument("nombre", nargs="?", default="", help="muestra una skill completa, o «bajar» para traer las de anthropics/skills")
    s.set_defaults(f=cmd_skills)
    s = sub.add_parser("nota")
    s.add_argument("texto", nargs="+")
    s.set_defaults(f=cmd_nota)
    s = sub.add_parser("tarea")
    s.add_argument("texto", nargs="+")
    s.add_argument("--fecha")
    s.set_defaults(f=cmd_tarea)
    sub.add_parser("tareas").set_defaults(f=cmd_tareas)
    s = sub.add_parser("hecho")
    s.add_argument("id", type=int)
    s.set_defaults(f=cmd_hecho)

    a = p.parse_args(argv)
    if proceso_elevado():
        print("ATLAS no se ejecuta como administrador. Ábrela con tu usuario normal.", file=sys.stderr)
        return 3
    if not getattr(a, "f", None):
        a = p.parse_args(["orbe"])
    if a.cmd == "modelo" and a.accion == "instalar" and not a.archivo:
        p.error("falta el archivo .gguf")
    return a.f(a)
