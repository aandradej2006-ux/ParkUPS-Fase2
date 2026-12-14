"""Abre seis consolas en Windows. Ejecutar una sola vez desde PowerShell."""
import os
import subprocess
import sys
from pathlib import Path
from protocolo import argumentos


def main():
    p = argumentos("Dos paneles, tres garitas y un administrador", ("tcp", "udp", "admin"))
    cfg = p.parse_args()
    if os.name != "nt":
        p.error("Este lanzador usa las ventanas de Windows. En Linux abra cada cliente por separado.")
    carpeta = Path(__file__).resolve().parent

    def abrir(archivo, *opciones):
        subprocess.Popen([sys.executable, str(carpeta / archivo), "--host", cfg.host, *opciones],
                         creationflags=subprocess.CREATE_NEW_CONSOLE)

    udp = ["--port-udp", str(cfg.port_udp)]
    for nombre in ("P1", "P2"):
        abrir("panel.py", *udp, "--nombre", nombre)
    for nombre in ("G-A1", "G-B1", "G-B2"):
        modo = ["--tasa", "12", "--ver-latidos"] if nombre == "G-A1" else ["--manual"]
        abrir("garita.py", *udp, "--port-tcp", str(cfg.port_tcp),
              "--garita", nombre, "--zona", nombre[2], *modo)
    abrir("admin.py", "--port-admin", str(cfg.port_admin))
    print("Se abrieron seis ventanas. Cierre cada una con Ctrl+C al terminar.")


if __name__ == "__main__":
    main()
