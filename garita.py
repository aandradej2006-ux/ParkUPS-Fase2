"""Simulador de una garita. Un hilo separado mantiene los latidos UDP."""
import random
import re
import socket
import string
import threading
import time
import uuid
from datetime import datetime

from protocolo import argumentos, codificar, conexion, pedir, positivo


def evento(garita, zona, mov, placa, vehiculo="AUTO"):
    return {"tipo": "EVENTO", "id": uuid.uuid4().hex, "garita": garita, "zona": zona,
            "mov": mov, "placa": placa, "vehiculo": vehiculo,
            "ts": datetime.now().astimezone().isoformat(timespec="seconds")}


def latidos(cfg):
    destino = (cfg.host, cfg.port_udp)
    mensaje = codificar({"tipo": "LATIDO", "garita": cfg.garita, "zona": cfg.zona})
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        while True:
            try:
                sock.sendto(mensaje, destino)
                if cfg.ver_latidos:
                    print(f"\n{time.strftime('%H:%M:%S')} LATIDO UDP enviado, sin confirmación", flush=True)
            except OSError as exc:
                print("Error UDP:", exc, flush=True)
            time.sleep(cfg.latido)


def siguiente(cfg, presentes):
    if cfg.manual:
        while True:
            try:
                orden = input("ENTRADA placa / SALIDA placa / FIN > ").upper().split()
            except EOFError:
                return None
            if orden == ["FIN"]:
                return None
            if (len(orden) == 2 and orden[0] in ("ENTRADA", "SALIDA")
                    and re.fullmatch(r"[A-Z]{3}-[0-9]{4}", orden[1])):
                return evento(cfg.garita, cfg.zona, *orden)
            print("Ejemplo: ENTRADA GBA-1234")
    if presentes and random.random() < 0.45:
        placa = random.choice(list(presentes))
        return evento(cfg.garita, cfg.zona, "SALIDA", placa, presentes[placa])
    letras = "".join(random.choices(string.ascii_uppercase, k=2))
    placa = f"G{letras}-{random.randint(1, 9999):04d}"
    return evento(cfg.garita, cfg.zona, "ENTRADA", placa, random.choice(["AUTO", "CAMIONETA"]))


def main():
    p = argumentos("Garita ParkUPS", ("tcp", "udp"))
    p.add_argument("--garita", required=True)
    p.add_argument("--zona", required=True, choices=list("ABC"))
    p.add_argument("--tasa", type=positivo, default=10, help="Eventos por minuto de esta garita")
    p.add_argument("--latido", type=positivo, default=2, help="Intervalo en segundos")
    p.add_argument("--manual", action="store_true")
    p.add_argument("--ver-latidos", action="store_true")
    cfg = p.parse_args()
    if not 1 <= len(cfg.garita.strip()) <= 32:
        p.error("Nombre de garita inválido")
    threading.Thread(target=latidos, args=(cfg,), daemon=True).start()
    presentes = {}
    pendiente = None
    fallos = 0
    sesion = None
    while True:
        try:
            with conexion(cfg.host, cfg.port_tcp) as canal:
                print(f"{cfg.garita} zona {cfg.zona} | TCP conectado | LATIDO UDP cada {cfg.latido}s",
                      flush=True)
                while True:
                    if pendiente is None:
                        pendiente = siguiente(cfg, presentes)
                        if pendiente is None:
                            return
                    r = pedir(canal, pendiente)
                    fallos = 0
                    if r.get("tipo") == "ERROR":
                        print("ERROR:", r.get("motivo"), flush=True)
                        pendiente = None
                        continue
                    if r.get("id") != pendiente["id"]:
                        raise ConnectionError("Respuesta sin identificación válida")
                    if sesion and sesion != r["sesion"]:
                        presentes.clear()
                        print("Nueva sesión del servidor. Se reinició la ocupación.")
                    sesion = r["sesion"]
                    placa, mov = pendiente["placa"], pendiente["mov"]
                    if r["tipo"] == "ACK":
                        if mov == "ENTRADA":
                            presentes[placa] = pendiente["vehiculo"]
                        else:
                            presentes.pop(placa, None)
                    elif r["motivo"] == "SIN_ENTRADA_PREVIA":
                        presentes.pop(placa, None)
                    print(mov, placa, "=>", r["tipo"], r["motivo"] or "", "libres:", r["libres"],
                          "id:", pendiente["id"][:8], flush=True)
                    pendiente = None
                    if not cfg.manual:
                        time.sleep(60 / cfg.tasa)
        except (OSError, EOFError) as exc:
            fallos += 1
            espera = min(2 ** min(fallos - 1, 3), 8)
            print(f"TCP interrumpido ({exc}). Reintento {fallos} en {espera} s.", flush=True)
            time.sleep(espera)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nGarita detenida.")
