"""Central de ParkUPS. Todos los datos pertenecen a la ejecución en curso."""
import queue
import random
import re
import socket
import sys
import threading
import time
import uuid

from protocolo import argumentos, codificar, decodificar, enviar, positivo, recibir


def error(motivo):
    return {"tipo": "ERROR", "motivo": motivo}


class Central:
    def __init__(self, config):
        self.config = config
        self.sesion = uuid.uuid4().hex[:10]
        self.lock = threading.Lock()
        self.zonas = {z: {"capacidad": n, "bloqueada": False, "placas": set()}
                      for z, n in zip("ABC", config.capacidades)}
        self.historial = []
        self.respuestas = {}
        self.latidos = {}
        self.activas = set()
        self.paneles = {}
        self.seq = 0
        self.cola = queue.Queue()

    def resumen(self, zona):
        datos = self.zonas[zona]
        ocupados = len(datos["placas"])
        return {"capacidad": datos["capacidad"], "ocupados": ocupados,
                "libres": datos["capacidad"] - ocupados, "bloqueada": datos["bloqueada"]}

    def estado(self):
        return {"tipo": "ESTADO", "sesion": self.sesion, "seq": self.seq,
                "zonas": {z: self.resumen(z) for z in self.zonas},
                "garitas": {g: "ACTIVA" if g in self.activas else "INACTIVA"
                            for g in self.latidos}}

    def publicar(self):
        # Se llama bajo el lock. Un único emisor envía las copias en orden fuera del lock.
        self.seq += 1
        self.cola.put((self.estado(), list(self.paneles)))

    def evento(self, m):
        campos = ("id", "garita", "zona", "mov", "placa", "vehiculo", "ts")
        if m.get("tipo") != "EVENTO" or any(
            not isinstance(m.get(k), str) or not 1 <= len(m[k].strip()) <= 64 for k in campos
        ):
            return error("CAMPOS_INVALIDOS")
        zona, mov, placa = m["zona"], m["mov"], m["placa"]
        if zona not in self.zonas or mov not in ("ENTRADA", "SALIDA"):
            return error("ZONA_O_MOVIMIENTO_INVALIDO")
        if not re.fullmatch(r"[A-Z]{3}-[0-9]{4}", placa):
            return error("PLACA_INVALIDA")
        clave = (m["garita"], m["id"])
        datos = {k: m[k] for k in campos}
        if clave in self.respuestas:
            anterior, resultado = self.respuestas[clave]
            return resultado if anterior == datos else error("ID_REUTILIZADO")

        z = self.zonas[zona]
        motivo = None
        if mov == "ENTRADA":
            if z["bloqueada"]:
                motivo = "ZONA_BLOQUEADA"
            elif len(z["placas"]) >= z["capacidad"]:
                motivo = "ZONA_LLENA"
            elif any(placa in otra["placas"] for otra in self.zonas.values()):
                motivo = "PLACA_YA_PRESENTE"
            else:
                z["placas"].add(placa)
        elif placa not in z["placas"]:
            motivo = "SIN_ENTRADA_PREVIA"
        else:
            z["placas"].remove(placa)

        if motivo is None:
            self.publicar()
        respuesta = {"tipo": "NACK" if motivo else "ACK", "id": m["id"],
                     "zona": zona, "motivo": motivo, "sesion": self.sesion,
                     "seq": self.seq, **self.resumen(zona)}
        self.respuestas[clave] = (datos, respuesta)
        self.historial.append({**datos, "resultado": respuesta["tipo"], "motivo": motivo})
        print(m["garita"], mov, placa, zona, respuesta["tipo"], motivo or "",
              "libres:", respuesta["libres"], flush=True)
        return respuesta

    def administrar(self, m):
        op, zona, n = m.get("tipo"), m.get("zona"), m.get("n")
        if op == "HISTORIAL":
            if type(n) is not int or not 1 <= n <= 1000:
                return error("USE_N_ENTRE_1_Y_1000")
            return {"tipo": "ACK", "eventos": self.historial[-n:]}
        if op == "CONSULTAR" and zona is None:
            return {**self.estado(), "tipo": "ACK", "perdida": self.config.perdida,
                    "paneles": len(self.paneles), "eventos": len(self.historial)}
        if not isinstance(zona, str) or zona not in self.zonas:
            return error("ZONA_INVALIDA")
        z = self.zonas[zona]
        if op == "CAPACIDAD":
            if type(n) is not int or not 1 <= n <= 10**9 or n < len(z["placas"]):
                return error("CAPACIDAD_INVALIDA")
            z["capacidad"] = n
        elif op in ("BLOQUEAR", "DESBLOQUEAR"):
            z["bloqueada"] = op == "BLOQUEAR"
        elif op != "CONSULTAR":
            return error("COMANDO_INVALIDO")
        if op != "CONSULTAR":
            self.publicar()
        return {"tipo": "ACK", "zona": zona, **self.resumen(zona)}

    def atender(self, cliente, funcion):
        with cliente, cliente.makefile("rb") as lector:
            try:
                while True:
                    try:
                        solicitud = recibir(lector)
                        with self.lock:
                            respuesta = funcion(solicitud)
                    except (ValueError, RecursionError):
                        respuesta = error("JSON_INVALIDO")
                    enviar(cliente, respuesta)
            except (EOFError, OSError):
                pass  # Solo finaliza el hilo de este cliente.

    def escuchar(self, servidor, funcion):
        while True:
            cliente, _ = servidor.accept()
            hilo(self.atender, cliente, funcion)

    def udp(self, sock):
        while True:
            try:
                datos, origen = sock.recvfrom(65535)
                m = decodificar(datos)
            except (ValueError, OSError, RecursionError):
                continue
            with self.lock:
                ahora = time.monotonic()
                if m.get("tipo") == "SUSCRIBIR":
                    self.paneles[origen] = ahora
                    self.cola.put(({**self.estado(), "inicial": True}, [origen]))
                elif m.get("tipo") == "LATIDO":
                    nombre = m.get("garita")
                    if not isinstance(nombre, str) or not 1 <= len(nombre) <= 32:
                        continue
                    self.latidos[nombre] = ahora
                    if nombre not in self.activas:
                        self.activas.add(nombre)
                        print(nombre, "ACTIVA", flush=True)
                        self.publicar()

    def difundir(self, sock):
        while True:
            estado, destinos = self.cola.get()
            datos = codificar(estado)
            for destino in destinos:
                if random.random() < self.config.perdida:
                    print("UDP omitido seq", estado["seq"], destino, flush=True)
                    continue
                try:
                    sock.sendto(datos, destino)
                except OSError as exc:
                    print("UDP:", exc, flush=True)

    def vigilar(self):
        while True:
            time.sleep(0.25)
            with self.lock:
                ahora = time.monotonic()
                for nombre in list(self.activas):
                    if ahora - self.latidos[nombre] >= self.config.inactividad:
                        self.activas.remove(nombre)
                        print(nombre, "INACTIVA", flush=True)
                        self.publicar()
                self.paneles = {ip: t for ip, t in self.paneles.items() if ahora - t < 45}


def hilo(funcion, *args):
    threading.Thread(target=funcion, args=args, daemon=True).start()


def main():
    p = argumentos("Servidor central de ParkUPS", ("tcp", "admin", "udp"))
    p.add_argument("--capacidades", type=int, nargs=3, default=[100, 200, 50], metavar=("A", "B", "C"))
    p.add_argument("--inactividad", type=positivo, default=6)
    p.add_argument("--perdida", type=float, default=0, help="Probabilidad de omitir ESTADO, de 0 a 1")
    cfg = p.parse_args()
    if not 0 <= cfg.perdida <= 1 or min(cfg.capacidades) < 1 or cfg.port_tcp == cfg.port_admin:
        p.error("Revise pérdida, capacidades y puertos TCP distintos.")
    central = Central(cfg)
    with socket.socket() as eventos, socket.socket() as admin, socket.socket(
        socket.AF_INET, socket.SOCK_DGRAM
    ) as udp:
        for sock, puerto in ((eventos, cfg.port_tcp), (admin, cfg.port_admin)):
            # Permite reiniciar el laboratorio en Ubuntu tras cerrar conexiones TCP.
            if sys.platform != "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((cfg.host, puerto))
            sock.listen()
        udp.bind((cfg.host, cfg.port_udp))
        print(f"ParkUPS {cfg.host} | TCP {cfg.port_tcp} | admin {cfg.port_admin} | "
              f"UDP {cfg.port_udp} | pérdida {cfg.perdida:.0%} | sesión {central.sesion}", flush=True)
        hilo(central.escuchar, eventos, central.evento)
        hilo(central.escuchar, admin, central.administrar)
        hilo(central.udp, udp)
        hilo(central.difundir, udp)
        central.vigilar()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nCentral detenido. El historial en memoria termina con esta sesión.")
    except OSError as exc:
        raise SystemExit(f"No se pudo abrir el servidor: {exc}")
