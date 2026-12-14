"""Cliente de administración interactivo o de un solo comando."""
import json
from protocolo import argumentos, conexion, pedir

AYUDA = "CONSULTAR [zona] | CAPACIDAD zona n | BLOQUEAR zona | DESBLOQUEAR zona | HISTORIAL n | FIN"


def comando(texto):
    partes = texto.upper().split()
    if not partes:
        raise ValueError(AYUDA)
    op, *args = partes
    if op == "CONSULTAR" and not args:
        return {"tipo": op}
    if op in ("BLOQUEAR", "DESBLOQUEAR", "CONSULTAR") and len(args) == 1:
        return {"tipo": op, "zona": args[0]}
    if op == "CAPACIDAD" and len(args) == 2:
        return {"tipo": op, "zona": args[0], "n": int(args[1])}
    if op == "HISTORIAL" and len(args) == 1:
        return {"tipo": op, "n": int(args[0])}
    raise ValueError(AYUDA)


def main():
    p = argumentos("Administrador de ParkUPS", ("admin",))
    p.add_argument("orden", nargs="*")
    cfg = p.parse_args()
    if not cfg.orden:
        print(AYUDA)
    while True:
        texto = " ".join(cfg.orden) if cfg.orden else input("admin > ")
        if texto.strip().upper() == "FIN":
            return
        try:
            solicitud = comando(texto)
            with conexion(cfg.host, cfg.port_admin) as canal:
                r = pedir(canal, solicitud)
            if "eventos" in r and isinstance(r["eventos"], list):
                print("Historial:", len(r["eventos"]))
                for e in r["eventos"]:
                    print(e["ts"], e["garita"], e["zona"], e["mov"], e["placa"],
                          e["resultado"], e["motivo"] or "")
            else:
                print(json.dumps(r, ensure_ascii=False, indent=2))
        except (ValueError, EOFError, OSError) as exc:
            print("Revise comando o conexión:", exc)
        if cfg.orden:
            return


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
