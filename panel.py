"""Suscripción UDP. Cada actualización contiene la foto completa de las zonas."""
import os
import socket
import sys
import time
from protocolo import argumentos, codificar, decodificar

SUSCRIBIR = codificar({"tipo": "SUSCRIBIR"})


class Secuencia:
    def __init__(self):
        self.ultimo = None
        self.faltan = set()
        self.atrasados = 0
        self.duplicados = 0

    def aceptar(self, seq, inicial=False):
        if self.ultimo is not None:
            if seq < self.ultimo:
                self.atrasados += 1
                self.faltan.discard(seq)
                return False
            if seq == self.ultimo:
                if not inicial:
                    self.duplicados += 1
                return False
            self.faltan.update(range(self.ultimo + 1, seq))
        self.ultimo = seq
        return True


def mostrar(nombre, estado, cuenta):
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")
    print(f"ParkUPS | {nombre} | sesión {estado['sesion']} | seq {cuenta.ultimo}")
    print("Zona    Capacidad   Ocupados   Libres   Estado")
    for zona, d in estado["zonas"].items():
        situacion = "BLOQUEADA" if d["bloqueada"] else "ABIERTA"
        print(f"{zona:6} {d['capacidad']:10} {d['ocupados']:10} {d['libres']:8}   {situacion}")
    print("Garitas:", "  ".join(f"{g} {v}" for g, v in sorted(estado["garitas"].items())) or "Sin latidos")
    print("Faltantes detectados:", len(cuenta.faltan), "| Atrasados:", cuenta.atrasados,
          "| Duplicados:", cuenta.duplicados, flush=True)


def main():
    p = argumentos("Panel UDP de ParkUPS", ("udp",))
    p.add_argument("--nombre", default="Panel")
    cfg = p.parse_args()
    destino = (socket.gethostbyname(cfg.host), cfg.port_udp)
    renovar = 0
    ultimo_contacto = time.monotonic()
    sesion = None
    anteriores = set()
    estado = None
    cuenta = Secuencia()
    aviso = False
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(0.5)
        print("Esperando ESTADO de", destino, flush=True)
        while True:
            ahora = time.monotonic()
            if ahora >= renovar:
                sock.sendto(SUSCRIBIR, destino)
                renovar = ahora + (10 if sesion and not aviso else 2)
            if ahora - ultimo_contacto > 22 and not aviso:
                print("Sin actualización reciente. Renovando suscripción...", flush=True)
                aviso = True
            try:
                datos, origen = sock.recvfrom(65535)
                if origen != destino:
                    continue
                m = decodificar(datos)
            except (OSError, ValueError):
                continue
            if m.get("tipo") != "ESTADO" or m["sesion"] in anteriores:
                continue
            if m["sesion"] != sesion:
                anteriores.add(sesion)
                sesion = m["sesion"]
                cuenta = Secuencia()
            ultimo_contacto = time.monotonic()
            previo = aviso
            aviso = False
            if cuenta.aceptar(m["seq"], m.get("inicial", False)):
                estado = m
            elif m.get("inicial") and not previo:
                continue
            mostrar(cfg.nombre, estado, cuenta)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
