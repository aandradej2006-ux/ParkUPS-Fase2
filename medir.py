"""Ensayo controlado en zona C. Ejecutar sin otras garitas ni cambios administrativos."""
import csv
import select
import socket
import time
import uuid
from datetime import datetime
from pathlib import Path

from garita import evento
from panel import SUSCRIBIR, Secuencia
from protocolo import argumentos, conexion, decodificar, pedir


def medir(cfg):
    destino = (socket.gethostbyname(cfg.host), cfg.port_udp)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as panel, conexion(
        cfg.host, cfg.port_admin
    ) as admin, conexion(cfg.host, cfg.port_tcp) as garita:
        base = pedir(admin, {"tipo": "CONSULTAR"})
        zona = base["zonas"]["C"]
        if zona["ocupados"] or zona["bloqueada"] or "ACTIVA" in base["garitas"].values():
            raise ValueError("C debe estar vacía y abierta. Cierre las garitas y espere su inactividad.")
        if base["perdida"] == 1:
            raise ValueError("Con pérdida total no se puede confirmar la suscripción.")
        print(f"Central {cfg.host} | sesión {base['sesion']} | --perdida {base['perdida']}")
        for _ in range(20):
            panel.sendto(SUSCRIBIR, destino)
            if select.select([panel], [], [], 0.4)[0]:
                datos, origen = panel.recvfrom(65535)
                if origen == destino and decodificar(datos).get("inicial"):
                    break
        else:
            raise ValueError("Sin ESTADO inicial. Revise la red UDP o la pérdida.")
        cuenta = Secuencia()
        cuenta.aceptar(base["seq"])
        secuencias = set()
        ids = set()
        placa = f"GPR-{uuid.uuid4().int % 10000:04d}"

        def recoger(segundos):
            hasta = time.monotonic() + segundos
            while time.monotonic() < hasta:
                if not select.select([panel], [], [], max(0, hasta - time.monotonic()))[0]:
                    break
                datos, origen = panel.recvfrom(65535)
                if origen != destino:
                    continue
                m = decodificar(datos)
                if m.get("inicial") or m["sesion"] != base["sesion"]:
                    continue
                secuencias.add(m["seq"])
                cuenta.aceptar(m["seq"])

        for i in range(cfg.n):
            mov = "ENTRADA" if i % 2 == 0 else "SALIDA"
            m = evento("PRUEBA-C", "C", mov, placa)
            r = pedir(garita, m)
            if r.get("tipo") != "ACK" or r.get("id") != m["id"]:
                raise ValueError(f"Evento sin confirmar: {r}. Reinicie en una sesión de prueba limpia.")
            ids.add(m["id"])
            recoger(0.015)
        recoger(0.6)
        fin = pedir(admin, {"tipo": "CONSULTAR"})
        historial = pedir(admin, {"tipo": "HISTORIAL", "n": cfg.n})["eventos"]
        registrados = {e["id"] for e in historial if e["resultado"] == "ACK"}
        if (fin["sesion"] != base["sesion"] or fin["seq"] - base["seq"] != cfg.n
                or fin["eventos"] - base["eventos"] != cfg.n or fin["zonas"]["C"]["ocupados"]):
            raise ValueError("Hubo actividad externa o un reinicio. Repita el ensayo aislado.")
        esperadas = set(range(base["seq"] + 1, fin["seq"] + 1))
        faltan = esperadas - secuencias
        print(f"TCP: {len(ids)}/{cfg.n} ACK | {len(ids & registrados)} confirmados en HISTORIAL")
        print(f"UDP: {cfg.n} estados esperados | {cfg.n - len(faltan)} recibidos | "
              f"{len(faltan)} perdidos ({len(faltan)/cfg.n:.1%}) | {cuenta.atrasados} atrasados")
        print("Secuencias ausentes:", sorted(faltan) or "ninguna")
        if ids != registrados:
            raise ValueError("Los identificadores TCP y el historial difieren.")
        return [datetime.now().isoformat(timespec="seconds"), cfg.host, base["sesion"],
                base["perdida"], cfg.n, len(ids), len(registrados), cfg.n - len(faltan),
                len(faltan), cuenta.atrasados, round(100 * len(faltan) / cfg.n, 2)]


def main():
    p = argumentos("Ensayo de pérdidas TCP/UDP de ParkUPS", ("tcp", "udp", "admin"))
    p.add_argument("--n", type=int, default=100)
    cfg = p.parse_args()
    if not 2 <= cfg.n <= 1000 or cfg.n % 2:
        p.error("Use un número par de 2 a 1000.")
    fila = medir(cfg)
    ruta = Path("resultados.csv")
    with ruta.open("a", newline="", encoding="utf-8") as archivo:
        salida = csv.writer(archivo, delimiter=";")
        if archivo.tell() == 0:
            salida.writerow(["fecha", "servidor", "sesion", "perdida_configurada", "eventos",
                             "ack", "historial", "udp_recibidos", "udp_perdidos", "atrasados",
                             "porcentaje_perdido"])
        salida.writerow(fila)
    print("Resultado agregado a", ruta.resolve())


if __name__ == "__main__":
    try:
        main()
    except (OSError, EOFError, ValueError) as exc:
        raise SystemExit(f"Ensayo interrumpido: {exc}")
