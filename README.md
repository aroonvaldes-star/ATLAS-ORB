# ATLAS ORB

**ATLAS** es tu asistente e ingeniera de inteligencia artificial local que vive directamente en tu computadora (**Windows 11** y **Linux Fedora / KDE Plasma**). Es un sistema propio e independiente: tiene su motor local, su memoria persistente, su voz, su personalidad dual (compañera cercana y modo ingeniera) y su avatar: **un orbe holográfico 3D que flota libre sobre todas tus pantallas y ventanas**, dejando pasar los clics al escritorio. Funciona 100% sin internet y, cuando hay red y algo requiere datos recientes, lo investiga citando fuentes.

> **Estado: versión 2.0.0 (`aroonvaldes-star/ATLAS-ORB`).** Verificada en **Fedora 44 KDE Plasma** (RTX 3050 4 GB VRAM con Ollama + `nemotron-3-nano:4b`, voz `Piper es_MX` + oído `whisper.cpp`, visión/OCR con Spectacle + Tesseract y Orbe 3D transparente multi-monitor) y en **Windows 11** (instalador `instalar.bat`, `actualizar.bat` y compilación automática de `atlas-escritorio.exe` en GitHub Actions). Comparte su memoria SQLite (`atlas.db`) y skills con **ATLAS CLI v3.0**.

![Estados del orbe: procesando, buscando, hablando y activa en tecnología](docs/capturas/estados.png)

## Qué hace

| Capacidad | Detalle |
| :--- | :--- |
| **Motor local híbrido (Ollama + llama.cpp)** | Usa automáticamente **Ollama** (`127.0.0.1:11434`, modelo `atlas` / `nemotron-3-nano:4b`) para respuesta inmediata (~1.3 s en RTX 3050), o lanza `llama-server` (`llama.cpp` embebido en `127.0.0.1:8181`) ajustando capas y contexto a tus 4 GB de VRAM. En Windows vive en un Job Object (`KILL_ON_JOB_CLOSE`). |
| **Orbe 3D libre en el escritorio (Multi-Monitor)** | Flota transparente sobre todas tus ventanas y pantallas (`escritorio_linux.py` con `PySide6` + `XShapeInput` en Linux KDE/Wayland, y **Tauri** en Windows). Esquiva el cursor cuando pasas rápido, permite **arrastrarlo con el ratón a cualquier pantalla o esquina** (doble clic para volver al vuelo libre) y despliega su barra de escritura justo debajo al darle clic. |
| **Personalidad dual adaptativa** | Cálida, directa y en español de México al conversar en el Orbe, por voz o desde el celular; precisa, quirúrgica y técnica cuando trabajas en código, depuración o Git. Editable en `personalidad.md`. |
| **Memoria unificada de ti (`atlas.db`)** | SQLite con FTS5: quién eres, tus gustos, proyectos, notas, tareas y documentos indexados. Compartida en tiempo real con la TUI de ingeniería (`ATLAS`). Filtra contraseñas, tarjetas y claves para no guardarlas nunca. |
| **Ve tu pantalla** | «Mira mi pantalla» o «¿qué ves?»: captura en Windows (Win32 DPI-aware + `Windows.Media.Ocr`) y en Linux (`Spectacle` + `Tesseract` en español), o usa un modelo con visión (`mmproj`). |
| **Herramientas de ingeniería y archivos** | `analizar_carpeta`, `buscar_codigo` (regex/texto ignorando `node_modules`/`bin`/`obj`), `leer_archivo` (completo o paginado por líneas `inicio`/`fin`), `editar_archivo` (muestra diff unificado y crea respaldo `.atlas-bak`), `escribir_archivo`, `orden` clasificada por seguridad y lectura de **todas tus particiones y discos externos**. |
| **Skills (`SKILL.md`)** | Formato estándar Agent Skills (`crear-skill`, `revisar-codigo`, `mensaje-commit`, `explicar-error`, más las tuyas o las de `anthropics/skills`). |
| **Voz 100% local** | Oído con `whisper.cpp` y habla natural con `Piper` (`es_MX-claude-high.onnx`). El orbe late al ritmo de la voz. |
| **Cerebro grande opcional (`OmniRoute`)** | Conecta `http://127.0.0.1:20128/v1` (`modelo: auto`) para rotar entre proveedores con cuota gratis (`Groq`, `Cerebras`, `OpenRouter`, `Gemini`) sin detenerse, auditando quién contestó en `estado/auditoria.jsonl`. |
| **Seguridad cerrada por defecto** | Rechaza correr como `root`/Administrador. Bloquea formateo, particionado, arranque, BitLocker y borrado masivo. Toda escritura u orden con efecto exige código de 4 cifras en pantalla. |
| **Celular en red local** | Conexión directa celular ↔ PC con TLS propio y emparejamiento de 6 cifras sin pasar por la nube. |

---

## Estructura del repositorio

```text
atlas/                  núcleo multiplataforma en Python
  nucleo.py             cerebro agéntico (pasos ACCION/FINAL, aprendizaje, eventos SSE)
  motor.py              MotorOllama + MotorLlama (llama.cpp) + MotorRemoto + MotorSimulado
  escritorio_linux.py   orbe 3D transparente multi-monitor para Linux (KDE/XWayland + XShape)
  memoria.py            SQLite FTS5 (recuerdos, conocimiento, notas, tareas, documentos)
  herramientas.py       herramientas locales, web, particiones, buscar_codigo y editar_archivo
  pantalla.py           captura y OCR nativos para Windows 11 y Linux (Spectacle + Tesseract)
  voz.py                whisper.cpp, Piper es_MX y órdenes rápidas instantáneas
  politica.py           política de seguridad de órdenes y rutas (falla cerrada)
  omniroute.py          gestión y auditoría local de OmniRoute
  celular.py            emparejamiento y certificado TLS propio
  servidor.py           API local protegida por token para el Orbe y el celular
  diagnostico.py        verificación integral del sistema (GPU, Ollama/llama, voz, OCR, red)
  cli.py                interfaz de línea de comandos (`atlas` / `ATLAS orbe`)
ui/                     motor gráfico 3D del Orbe (Three.js sin CDN externo) e interfaz
desktop/src-tauri/      envoltorio transparente en Rust/Tauri v2 para Windows (multi-monitor)
skills/                 catálogo base de Agent Skills (`SKILL.md`)
oracle/                 guías y scripts de Cerebro Grande / OmniRoute
tests/                  suite automatizada pytest (Linux + Windows en GitHub Actions)
```

---

## Instalación y uso

### En Linux (Fedora 44 KDE Plasma / Ubuntu / Arch)

```bash
pip install -e ".[completo,pruebas]"

# Abrir el Orbe 3D flotando libre sobre todas tus pantallas
ATLAS orbe

# Controles rápidos del Orbe (ideales para atajos globales de KDE)
ATLAS orbe --escribir     # Abre o cierra la barra flotante de texto/micrófono
ATLAS orbe --libre        # Suelta el orbe si lo fijaste arrastrándolo
ATLAS orbe --esconder     # Oculta o muestra el orbe en pantalla
ATLAS orbe --salir        # Cierra el orbe de escritorio

# Diagnóstico completo y uso desde terminal
ATLAS diagnostico
ATLAS preguntar "¿Qué proyectos recuerdas que tengo activos?"
```

### En Windows 11

Doble clic en **`instalar.bat`** (sin «Ejecutar como administrador»). Configura Python, el entorno en `%LOCALAPPDATA%\ATLAS`, `llama.cpp` con CUDA 12 (o conecta tu Ollama local), `whisper.cpp`, `Piper` (`es_MX`), descarga `atlas-escritorio.exe` compilado por GitHub Actions y crea los accesos directos **ATLAS** y **ATLAS en ventana**. Para actualizar cambios futuros: doble clic en **`actualizar.bat`**. Ver guía detallada en [PRUEBA-WINDOWS.md](PRUEBA-WINDOWS.md).

---

## Conexión con el celular

1. Dile a ATLAS **«conecta mi celular»**: te mostrará una dirección `https://192.168.x.x:8191/` y un código temporal de 6 cifras.
2. Abre esa dirección desde tu teléfono en el mismo Wi-Fi, acepta el certificado local de ATLAS e introduce el código.

![ATLAS en el celular: emparejar y conversar](docs/capturas/celular.png)

---

## Pruebas automáticas

```bash
python -m pytest -q
```
