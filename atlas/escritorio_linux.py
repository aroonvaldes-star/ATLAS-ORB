"""Envoltorio nativo de escritorio de ATLAS para Linux (KDE Plasma Wayland / X11).

Dibuja el Orbe 3D transparente flotando libremente por TODAS tus pantallas,
dejando pasar los clics a las ventanas de abajo mediante X11 ShapeInput sobre XWayland,
con barra flotante para escribir/hablar, icono en la bandeja del sistema y control IPC.
"""

from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any


class _XRectangle(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_short),
        ("y", ctypes.c_short),
        ("width", ctypes.c_ushort),
        ("height", ctypes.c_ushort),
    ]


class _X11ShapeMask:
    """Actualiza la máscara ShapeInput (tipo=2) sin recortar los gráficos WebGL."""

    SHAPE_INPUT = 2
    SHAPE_SET = 0

    def __init__(self) -> None:
        self.x11 = ctypes.CDLL("libX11.so.6")
        self.xext = ctypes.CDLL("libXext.so.6")
        self.x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XFlush.argtypes = [ctypes.c_void_p]
        self.xext.XShapeCombineRectangles.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ulong,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(_XRectangle),
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
        ]
        self.dpy = self.x11.XOpenDisplay(None)

    def aplicar(self, win_id: int, zonas: list[list[float]], margen: int = 8) -> None:
        if not self.dpy or not win_id:
            return
        limpias: list[_XRectangle] = []
        for z in zonas:
            if len(z) < 4:
                continue
            x = max(0, int(z[0]) - margen)
            y = max(0, int(z[1]) - margen)
            w = max(1, int(z[2]) + margen * 2)
            h = max(1, int(z[3]) + margen * 2)
            limpias.append(_XRectangle(x, y, min(65535, w), min(65535, h)))

        if limpias:
            arr = (_XRectangle * len(limpias))(*limpias)
            self.xext.XShapeCombineRectangles(
                ctypes.c_void_p(self.dpy),
                ctypes.c_ulong(win_id),
                self.SHAPE_INPUT,
                0,
                0,
                arr,
                len(limpias),
                self.SHAPE_SET,
                0,
            )
        else:
            self.xext.XShapeCombineRectangles(
                ctypes.c_void_p(self.dpy),
                ctypes.c_ulong(win_id),
                self.SHAPE_INPUT,
                0,
                0,
                None,
                0,
                self.SHAPE_SET,
                0,
            )
        self.x11.XFlush(ctypes.c_void_p(self.dpy))


def ruta_socket_control() -> Path:
    from .rutas import rutas

    r = rutas()
    r.crear()
    return r.estado / "escritorio.sock"


def enviar_accion_escritorio(accion: str) -> bool:
    """Envía una orden a una instancia abierta de ATLAS Escritorio (devuelve True si contestó)."""
    sock_path = ruta_socket_control()
    if not sock_path.exists():
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(1.5)
            s.connect(str(sock_path))
            s.sendall(accion.encode("utf-8"))
            resp = s.recv(64).decode("utf-8", "replace")
            return resp.startswith("ok")
    except OSError:
        return False


def _nucleo_responde(puerto: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/", timeout=1.2) as r:
            return b"atlas-token" in r.read(4096)
    except OSError:
        return False


def _icono_orbe(QtGui, QtCore):
    pix = QtGui.QPixmap(64, 64)
    pix.fill(QtCore.Qt.GlobalColor.transparent)
    p = QtGui.QPainter(pix)
    p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    grad = QtGui.QRadialGradient(32, 32, 28)
    grad.setColorAt(0.0, QtGui.QColor(220, 245, 255, 255))
    grad.setColorAt(0.35, QtGui.QColor(34, 211, 238, 240))
    grad.setColorAt(0.75, QtGui.QColor(59, 130, 246, 180))
    grad.setColorAt(1.0, QtGui.QColor(59, 130, 246, 0))
    p.setBrush(QtGui.QBrush(grad))
    p.setPen(QtCore.Qt.PenStyle.NoPen)
    p.drawEllipse(4, 4, 56, 56)
    pen = QtGui.QPen(QtGui.QColor(165, 243, 252, 200), 1.6)
    p.setPen(pen)
    p.setBrush(QtCore.Qt.BrushStyle.NoBrush)
    p.drawEllipse(10, 20, 44, 24)
    p.end()
    return QtGui.QIcon(pix)


def _construir_script_puente(qwebchannel_js: str) -> str:
    shim = r"""
(function() {
  const listeners = {};
  let backend = null;
  const cola = [];

  window.__atlasEmit = function(evento, payload) {
    const lista = listeners[evento] || [];
    for (const fn of lista) {
      try { fn({ payload }); } catch (e) { console.error(e); }
    }
  };

  function despachar(cmd, args) {
    const jsonArgs = JSON.stringify(args || {});
    if (backend) {
      backend.invocar(cmd, jsonArgs);
    } else {
      cola.push([cmd, jsonArgs]);
    }
  }

  window.__TAURI__ = {
    core: {
      invoke: function(cmd, args) {
        despachar(cmd, args);
        return Promise.resolve(null);
      }
    },
    event: {
      listen: function(evento, fn) {
        (listeners[evento] = listeners[evento] || []).push(fn);
        return Promise.resolve(function() {
          const arr = listeners[evento] || [];
          const idx = arr.indexOf(fn);
          if (idx >= 0) arr.splice(idx, 1);
        });
      }
    }
  };

  function conectar() {
    if (typeof qt !== 'undefined' && qt.webChannelTransport && typeof QWebChannel !== 'undefined') {
      new QWebChannel(qt.webChannelTransport, function(channel) {
        backend = channel.objects.puente;
        while (cola.length) {
          const [c, a] = cola.shift();
          backend.invocar(c, a);
        }
      });
    } else {
      setTimeout(conectar, 15);
    }
  }
  conectar();
})();
"""
    return qwebchannel_js + "\n;\n" + shim


def ejecutar_escritorio(puerto: int | None = None) -> int:
    # Forzar XWayland (xcb) antes de cargar Qt para tener transparencia ARGB en todos los monitores
    # y click-through dinámico con XShapeCombineRectangles sobre KDE Plasma Wayland y X11.
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    os.environ.setdefault(
        "QTWEBENGINE_CHROMIUM_FLAGS",
        "--enable-gpu-rasterization --ignore-gpu-blocklist --autoplay-policy=no-user-gesture-required",
    )

    from .config import cargar

    cfg = cargar()
    puerto_real = puerto if puerto is not None else int(cfg.web_port)

    # Si ya está abierto el orbe de escritorio, simplemente abre/cierra la barra de escritura
    if enviar_accion_escritorio("alternar_barra"):
        return 0

    try:
        from PySide6 import QtCore, QtGui, QtWebChannel, QtWebEngineCore, QtWebEngineWidgets, QtWidgets
    except ImportError:
        sys_py = Path("/usr/bin/python3")
        if sys_py.is_file() and Path(sys.executable).resolve() != sys_py.resolve():
            env = dict(os.environ)
            raiz_pkg = str(Path(__file__).resolve().parent.parent)
            env["PYTHONPATH"] = raiz_pkg + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
            os.execve(str(sys_py), [str(sys_py), "-m", "atlas", "orbe"], env)
        print(
            "Falta PySide6 + QtWebEngine para el orbe de escritorio en Linux.\n"
            "En Fedora: sudo dnf install python3-pyside6 qt6-qtwebengine",
            file=sys.stderr,
        )
        return 2

    # Arrancar núcleo de ATLAS en segundo plano si no está ya arriba
    atlas_propio = None
    servidor_propio = None
    if not _nucleo_responde(puerto_real):
        from .nucleo import Atlas
        from .servidor import crear_servidor

        atlas_propio = Atlas(cfg)
        servidor_propio = crear_servidor(atlas_propio, puerto_real)
        puerto_real = servidor_propio.server_address[1]
        cfg.rutas.estado.mkdir(parents=True, exist_ok=True)
        (cfg.rutas.estado / "puerto").write_text(str(puerto_real), encoding="utf-8")
        atlas_propio.arrancar_fondo()
        threading.Thread(target=servidor_propio.serve_forever, daemon=True).start()
        for _ in range(40):
            if _nucleo_responde(puerto_real):
                break
            time.sleep(0.1)

    app = QtWidgets.QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("ATLAS")

    # Leer qwebchannel.js integrado en Qt
    qf = QtCore.QFile(":/qtwebchannel/qwebchannel.js")
    qwc_js = ""
    if qf.open(QtCore.QIODevice.OpenModeFlag.ReadOnly):
        qwc_js = bytes(qf.readAll()).decode("utf-8", "replace")
        qf.close()
    codigo_inyeccion = _construir_script_puente(qwc_js)

    def configurar_perfil(perfil: QtWebEngineCore.QWebEngineProfile) -> None:
        script = QtWebEngineCore.QWebEngineScript()
        script.setName("atlas_tauri_bridge")
        script.setSourceCode(codigo_inyeccion)
        script.setInjectionPoint(QtWebEngineCore.QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QtWebEngineCore.QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        perfil.scripts().insert(script)

    perfil = QtWebEngineCore.QWebEngineProfile.defaultProfile()
    configurar_perfil(perfil)
    perfil.settings().setAttribute(
        QtWebEngineCore.QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False
    )

    class PaginaPermisos(QtWebEngineCore.QWebEnginePage):
        def __init__(self, parent=None):
            super().__init__(perfil, parent)
            self.featurePermissionRequested.connect(self._autorizar)

        def _autorizar(self, origin, feature):
            if feature in (
                QtWebEngineCore.QWebEnginePage.Feature.MediaAudioCapture,
                QtWebEngineCore.QWebEnginePage.Feature.MediaVideoCapture,
                QtWebEngineCore.QWebEnginePage.Feature.MediaAudioVideoCapture,
            ):
                self.setFeaturePermission(
                    origin,
                    feature,
                    QtWebEngineCore.QWebEnginePage.PermissionPolicy.PermissionGrantedByUser,
                )

    def geometria_escritorio_completo() -> QtCore.QRect:
        rect = QtCore.QRect()
        for s in app.screens():
            rect = rect.united(s.geometry())
        return rect if not rect.isEmpty() else QtCore.QRect(0, 0, 1920, 1080)

    virt = geometria_escritorio_completo()
    xshape = _X11ShapeMask()

    # 1. Ventana transparente a escritorio completo (abarca TODOS los monitores)
    orbe_win = QtWidgets.QWidget(
        None,
        QtCore.Qt.WindowType.FramelessWindowHint
        | QtCore.Qt.WindowType.WindowStaysOnTopHint
        | QtCore.Qt.WindowType.BypassWindowManagerHint
        | QtCore.Qt.WindowType.Tool,
    )
    orbe_win.setWindowTitle("ATLAS Orbe")
    orbe_win.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
    orbe_win.setAttribute(QtCore.Qt.WidgetAttribute.WA_NoSystemBackground, True)
    orbe_win.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    orbe_win.setGeometry(virt)

    orbe_view = QtWebEngineWidgets.QWebEngineView(orbe_win)
    orbe_view.setPage(PaginaPermisos(orbe_view))
    orbe_view.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
    orbe_view.page().setBackgroundColor(QtCore.Qt.GlobalColor.transparent)
    orbe_view.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.NoContextMenu)
    orbe_view.setGeometry(0, 0, virt.width(), virt.height())

    # 2. Ventana de la barra de entrada (recibe foco de teclado cuando se abre)
    barra_win = QtWidgets.QWidget(
        None,
        QtCore.Qt.WindowType.FramelessWindowHint
        | QtCore.Qt.WindowType.WindowStaysOnTopHint
        | QtCore.Qt.WindowType.Tool,
    )
    barra_win.setWindowTitle("Escríbele a ATLAS")
    barra_win.setFixedSize(620, 64)
    barra_view = QtWebEngineWidgets.QWebEngineView(barra_win)
    barra_view.setPage(PaginaPermisos(barra_view))
    barra_view.page().setBackgroundColor(QtGui.QColor(8, 12, 26, 255))
    barra_view.setContextMenuPolicy(QtCore.Qt.ContextMenuPolicy.NoContextMenu)
    barra_view.setGeometry(0, 0, 620, 64)

    estado_ui: dict[str, Any] = {
        "ancla": [virt.width() * 0.72 - 300, virt.height() * 0.5, 600.0],
        "zonas": [[virt.width() * 0.72 - 90, virt.height() * 0.38 - 90, 180, 180]],
        "arrastrando": False,
    }

    def emitir_a(vista: QtWebEngineWidgets.QWebEngineView, evento: str, payload: Any = None) -> None:
        datos = json.dumps(payload, ensure_ascii=False)
        vista.page().runJavaScript(f"window.__atlasEmit && window.__atlasEmit({json.dumps(evento)}, {datos});")

    def actualizar_mascara() -> None:
        if not orbe_win.isVisible():
            return
        if estado_ui["arrastrando"]:
            g = orbe_win.geometry()
            xshape.aplicar(int(orbe_win.winId()), [[0, 0, g.width(), g.height()]], margen=0)
        else:
            xshape.aplicar(int(orbe_win.winId()), estado_ui["zonas"], margen=8)

    def mostrar_barra(visible: bool) -> None:
        if visible:
            orbe_win.show()
            actualizar_mascara()
            ax, ay, ancho = estado_ui["ancla"]
            w = max(380, min(760, int(ancho)))
            barra_win.setFixedSize(w, 64)
            barra_view.setGeometry(0, 0, w, 64)

            g = orbe_win.geometry()
            px = int(g.x() + ax)
            py = int(g.y() + ay)
            # Ajustar dentro del monitor donde esté el punto para no cortarse abajo o a los lados
            pantalla = app.screenAt(QtCore.QPoint(px + w // 2, max(0, py))) or app.primaryScreen()
            if pantalla:
                sg = pantalla.availableGeometry()
                px = max(sg.left() + 12, min(px, sg.right() - w - 12))
                py = max(sg.top() + 12, min(py, sg.bottom() - 72))

            barra_win.move(px, py)
            emitir_a(orbe_view, "barra", True)
            emitir_a(orbe_view, "despertar", None)
            barra_win.show()
            barra_win.raise_()
            barra_win.activateWindow()
            barra_view.setFocus()
            emitir_a(barra_view, "enfocar", None)
        else:
            barra_win.hide()
            emitir_a(orbe_view, "barra", False)

    def alternar_barra() -> None:
        mostrar_barra(not barra_win.isVisible())

    def alternar_orbe() -> None:
        if orbe_win.isVisible():
            mostrar_barra(False)
            orbe_win.hide()
        else:
            orbe_win.show()
            actualizar_mascara()

    def activar_vuelo_libre() -> None:
        orbe_win.show()
        emitir_a(orbe_view, "vuelo_libre", None)

    class PuenteQt(QtCore.QObject):
        @QtCore.Slot(str, str)
        def invocar(self, cmd: str, raw_args: str) -> None:
            try:
                args = json.loads(raw_args) if raw_args else {}
            except json.JSONDecodeError:
                args = {}

            if cmd == "zonas":
                zonas = args.get("zonas")
                if isinstance(zonas, list):
                    estado_ui["zonas"] = zonas
                    actualizar_mascara()
            elif cmd == "anclar_barra":
                estado_ui["ancla"] = [
                    float(args.get("x", 400)),
                    float(args.get("y", 500)),
                    float(args.get("ancho", 600)),
                ]
            elif cmd == "arrastrando":
                estado_ui["arrastrando"] = bool(args.get("activo"))
                actualizar_mascara()
            elif cmd == "abrir_barra":
                mostrar_barra(True)
            elif cmd == "cerrar_barra":
                mostrar_barra(False)
            elif cmd == "desplazar":
                emitir_a(orbe_view, "desplazar", float(args.get("dy", 0)))

    puente = PuenteQt()
    canal_orbe = QtWebChannel.QWebChannel(orbe_view.page())
    canal_orbe.registerObject("puente", puente)
    orbe_view.page().setWebChannel(canal_orbe)

    canal_barra = QtWebChannel.QWebChannel(barra_view.page())
    canal_barra.registerObject("puente", puente)
    barra_view.page().setWebChannel(canal_barra)

    url_base = f"http://127.0.0.1:{puerto_real}/"
    orbe_view.setUrl(QtCore.QUrl(url_base))
    barra_view.setUrl(QtCore.QUrl(url_base + "?barra=1"))

    orbe_win.show()
    actualizar_mascara()

    # Reajustar automáticamente si se conecta o desconecta un monitor
    def reajustar_pantallas(*_args: Any) -> None:
        nuevo = geometria_escritorio_completo()
        orbe_win.setGeometry(nuevo)
        orbe_view.setGeometry(0, 0, nuevo.width(), nuevo.height())
        actualizar_mascara()

    app.screenAdded.connect(reajustar_pantallas)
    app.screenRemoved.connect(reajustar_pantallas)

    # Seguimiento suave del cursor (30 Hz)
    ultimo_cursor = {"x": -1, "y": -1}

    def enviar_cursor() -> None:
        if not orbe_win.isVisible():
            return
        pos = QtGui.QCursor.pos()
        g = orbe_win.geometry()
        rx, ry = pos.x() - g.x(), pos.y() - g.y()
        if rx != ultimo_cursor["x"] or ry != ultimo_cursor["y"]:
            ultimo_cursor["x"], ultimo_cursor["y"] = rx, ry
            emitir_a(orbe_view, "cursor", {"x": rx, "y": ry})

    reloj_cursor = QtCore.QTimer()
    reloj_cursor.timeout.connect(enviar_cursor)
    reloj_cursor.start(33)

    # Despachador hilo-seguro para órdenes recibidas por socket UNIX
    class DespachadorIPC(QtCore.QObject):
        orden = QtCore.Signal(str)

    ipc = DespachadorIPC()

    def ejecutar_orden_ipc(cmd: str) -> None:
        if cmd == "alternar_barra":
            alternar_barra()
        elif cmd == "alternar_orbe":
            alternar_orbe()
        elif cmd == "vuelo_libre":
            activar_vuelo_libre()
        elif cmd == "salir":
            app.quit()

    ipc.orden.connect(ejecutar_orden_ipc)

    sock_path = ruta_socket_control()
    try:
        sock_path.unlink(missing_ok=True)
    except OSError:
        pass

    def hilo_ipc() -> None:
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            srv.bind(str(sock_path))
            os.chmod(sock_path, 0o600)
            srv.listen(4)
            while True:
                conn, _ = srv.accept()
                with conn:
                    cmd = conn.recv(64).decode("utf-8", "replace").strip()
                    conn.sendall(b"ok\n")
                    if cmd and cmd != "ping":
                        ipc.orden.emit(cmd)
                    if cmd == "salir":
                        break
        except OSError:
            pass
        finally:
            srv.close()

    threading.Thread(target=hilo_ipc, daemon=True).start()

    # Icono en la bandeja del sistema de KDE Plasma
    icono = _icono_orbe(QtGui, QtCore)
    app.setWindowIcon(icono)
    tray = QtWidgets.QSystemTrayIcon(icono, app)
    tray.setToolTip("ATLAS · Orbe de Escritorio (Clic para escribir · Arrastra el orbe a donde quieras)")
    menu = QtWidgets.QMenu()
    acc_escribir = menu.addAction("💬 Escribirle / Hablarle")
    acc_escribir.triggered.connect(lambda: mostrar_barra(True))
    acc_libre = menu.addAction("✨ Vuelo libre por toda la pantalla")
    acc_libre.triggered.connect(activar_vuelo_libre)
    acc_mostrar = menu.addAction("👁 Esconder / Mostrar orbe")
    acc_mostrar.triggered.connect(alternar_orbe)
    menu.addSeparator()
    acc_salir = menu.addAction("🚪 Salir de ATLAS Escritorio")
    acc_salir.triggered.connect(app.quit)
    tray.setContextMenu(menu)
    tray.activated.connect(
        lambda reason: alternar_barra()
        if reason == QtWidgets.QSystemTrayIcon.ActivationReason.Trigger
        else None
    )
    tray.show()

    try:
        return app.exec()
    finally:
        try:
            sock_path.unlink(missing_ok=True)
        except OSError:
            pass
        if servidor_propio is not None:
            servidor_propio.shutdown()
        if atlas_propio is not None:
            atlas_propio.cerrar()
