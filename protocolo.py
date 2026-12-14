"""Protocolo común. Un objeto JSON por línea TCP o por datagrama UDP."""
import argparse
import json
import math
import socket
from contextlib import contextmanager

MAX_LINEA = 2 * 1024 * 1024


def positivo(texto):
    valor = float(texto)
    if not math.isfinite(valor) or valor <= 0:
        raise argparse.ArgumentTypeError("Indique un número positivo.")
    return valor


def puerto(texto):
    valor = int(texto)
    if not 1 <= valor <= 65535:
        raise argparse.ArgumentTypeError("Puerto fuera de rango.")
    return valor


def argumentos(descripcion, canales):
    p = argparse.ArgumentParser(description=descripcion)
    p.add_argument("--host", required=True, help="IP o nombre del servidor")
    for canal, numero in (("tcp", 5100), ("admin", 5101), ("udp", 5200)):
        if canal in canales:
            p.add_argument("--port-" + canal, type=puerto, default=numero)
    return p


def codificar(mensaje):
    return json.dumps(mensaje, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def decodificar(datos):
    mensaje = json.loads(datos.decode("utf-8"))
    if not isinstance(mensaje, dict):
        raise ValueError("Se esperaba un objeto JSON")
    return mensaje


def enviar(sock, mensaje):
    sock.sendall(codificar(mensaje) + b"\n")


def recibir(lector):
    linea = lector.readline(MAX_LINEA + 1)
    if not linea:
        raise EOFError("El servidor o cliente cerró la conexión")
    if len(linea) > MAX_LINEA or not linea.endswith(b"\n"):
        raise ConnectionError("Línea TCP incompleta o demasiado larga")
    return decodificar(linea)


@contextmanager
def conexion(host, puerto_tcp):
    with socket.create_connection((host, puerto_tcp), timeout=4) as sock:
        with sock.makefile("rb") as lector:
            yield sock, lector


def pedir(canal, mensaje):
    sock, lector = canal
    enviar(sock, mensaje)
    return recibir(lector)
