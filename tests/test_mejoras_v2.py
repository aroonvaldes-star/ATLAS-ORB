from __future__ import annotations

from pathlib import Path

from atlas.config import cargar
from atlas.confirmaciones import Confirmaciones
from atlas.diagnostico import diagnosticar
from atlas.herramientas import CajaDeHerramientas, unidades
from atlas.internet import Internet
from atlas.memoria import Memoria


def _crear_caja(tmp_path: Path, monkeypatch) -> tuple[CajaDeHerramientas, Confirmaciones]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "atlas_home"))
    cfg = cargar()
    cfg.rutas.crear()
    mem = Memoria(cfg.rutas.datos / "atlas.db")
    net = Internet(cfg)
    conf = Confirmaciones()
    caja = CajaDeHerramientas(cfg, mem, net, conf)
    return caja, conf


def test_buscar_codigo_y_paginacion_leer_archivo(tmp_path: Path, monkeypatch) -> None:
    caja, _ = _crear_caja(tmp_path, monkeypatch)
    try:
        proy = tmp_path / "proyecto"
        proy.mkdir()
        archivo = proy / "motor_demo.py"
        lineas = [f"linea_{i} = {i}" for i in range(1, 61)]
        lineas[24] = "def calcular_orbita_atlas(): return 42"
        archivo.write_text("\n".join(lineas) + "\n", encoding="utf-8")

        busqueda = caja.usar("buscar_codigo", {"patron": "calcular_orbita_atlas", "carpeta": str(proy)})
        assert "motor_demo.py:25:" in busqueda.texto

        rango = caja.usar("leer_archivo", {"ruta": str(archivo), "inicio": 24, "fin": 26})
        assert "[Líneas 24-26 de 60]" in rango.texto
        assert "25: def calcular_orbita_atlas()" in rango.texto
    finally:
        caja.memoria.cerrar()


def test_editar_archivo_propone_diff_y_crea_respaldo(tmp_path: Path, monkeypatch) -> None:
    caja, conf = _crear_caja(tmp_path, monkeypatch)
    try:
        archivo = tmp_path / "config_app.py"
        archivo.write_text("MODO = 'viejo'\nACTIVO = True\n", encoding="utf-8")

        prop = caja.usar(
            "editar_archivo",
            {"ruta": str(archivo), "buscar": "MODO = 'viejo'", "reemplazar": "MODO = 'atlas_v2'"},
        )
        assert prop.confirmacion is not None
        assert "-MODO = 'viejo'" in prop.confirmacion["descripcion"]
        assert "+MODO = 'atlas_v2'" in prop.confirmacion["descripcion"]

        res = conf.confirmar(prop.confirmacion["codigo"], por_voz=False)
        assert res["ok"] is True
        assert "MODO = 'atlas_v2'" in archivo.read_text(encoding="utf-8")
        assert (tmp_path / "config_app.py.atlas-bak").is_file()
    finally:
        caja.memoria.cerrar()


def test_unidades_detecta_particiones_y_diagnostico_rapido(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path / "diag_home"))
    lista = unidades()
    assert len(lista) >= 1
    assert all("unidad" in u and "libre_gb" in u for u in lista)

    rep = diagnosticar(rapido=True)
    assert (cargar().rutas.estado / "diagnostico.txt").is_file()
    assert rep.lineas
