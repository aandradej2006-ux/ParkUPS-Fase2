# ParkUPS · Comunicación con sockets TCP y UDP

Sistemas Distribuidos, Universidad Politécnica Salesiana. Entregable 2 de Ángel Andrade y Eduardo Chávez.

ParkUPS simula las garitas de un parqueadero. El servidor valida cada entrada y salida, actualiza los cupos por zona y envía la ocupación a dos paneles.

## Requisitos

Python 3.10 o superior y dos equipos que se comuniquen por red. El proyecto usa solo la biblioteca estándar de Python. En el laboratorio se usó una máquina virtual Ubuntu Server en VirtualBox y un anfitrión Windows.

| Canal | Puerto del servidor | Función |
| --- | --- | --- |
| TCP | 5100 | Movimientos de las garitas y respuestas ACK o NACK |
| TCP | 5101 | Consultas, capacidad, bloqueos e historial |
| UDP | 5200 | Latidos, suscripciones y estados de ocupación |

`protocolo.py` contiene las funciones compartidas. Cada mensaje TCP es una línea JSON y cada datagrama UDP contiene un objeto JSON.

## 1. Iniciar el servidor en Ubuntu

Copia `servidor.py` y `protocolo.py` en la misma carpeta y abre una terminal allí. Usa `ip -br -4 addr` para identificar la IP del adaptador solo anfitrión. Sustituye la IP del ejemplo en ambos equipos si es distinta.

```bash
python3 servidor.py --host 192.168.56.101 --port-tcp 5100 --port-admin 5101 --port-udp 5200 --perdida 0
```

## 2. Abrir los clientes en Windows

Desde la carpeta del proyecto, ejecuta en PowerShell

```powershell
python abrir_demo.py --host 192.168.56.101 --port-tcp 5100 --port-admin 5101 --port-udp 5200
```

Se abren seis consolas. G-A1 genera movimientos automáticos, G-B1 y G-B2 aceptan órdenes manuales, P1 y P2 muestran el estado y el administrador controla las zonas.

<details>
<summary>Inicio manual de las seis consolas</summary>

Como alternativa al lanzador, ejecuta cada línea en una terminal distinta desde la carpeta del proyecto.

```powershell
python panel.py --host 192.168.56.101 --port-udp 5200 --nombre P1
python panel.py --host 192.168.56.101 --port-udp 5200 --nombre P2
python garita.py --host 192.168.56.101 --port-tcp 5100 --port-udp 5200 --garita G-A1 --zona A --tasa 12 --latido 2 --ver-latidos
python garita.py --host 192.168.56.101 --port-tcp 5100 --port-udp 5200 --garita G-B1 --zona B --manual
python garita.py --host 192.168.56.101 --port-tcp 5100 --port-udp 5200 --garita G-B2 --zona B --manual
python admin.py --host 192.168.56.101 --port-admin 5101
```

</details>

## 3. Comprobar el último cupo

Con la zona B vacía, ejecuta las órdenes en este orden.

| Consola | Orden | Resultado esperado |
| --- | --- | --- |
| Administrador | `CAPACIDAD B 1` | Queda un cupo libre |
| G-B1 | `ENTRADA GBA-1234` | ACK y cero libres |
| G-B2 | `ENTRADA GBB-2222` | NACK por ZONA_LLENA |
| Administrador | `CAPACIDAD B 3` | Quedan dos cupos libres |
| Administrador | `BLOQUEAR B` | Los paneles muestran el bloqueo |
| G-B2 | `ENTRADA GBB-2222` | NACK por ZONA_BLOQUEADA |
| G-B1 | `SALIDA GBA-1234` | ACK y tres libres |
| Administrador | `DESBLOQUEAR B` | Se habilitan los ingresos |

Usa `CONSULTAR B` e `HISTORIAL 10` en el administrador para revisar el resultado. Cierra G-B2 y espera unos 6 segundos para observar su inactividad. Para recuperarla, ejecuta de nuevo su comando manual.

Si detienes el servidor con Ctrl+C, G-A1 reintenta la conexión TCP y sigue enviando latidos UDP. Al reiniciar, el servidor comienza una sesión vacía porque guarda la ocupación y el historial en memoria.

## 4. Medir la pérdida UDP

Cierra los clientes. Inicia el servidor con `--perdida 0` y ejecuta una vez en Windows

```powershell
python medir.py --host 192.168.56.101 --port-tcp 5100 --port-admin 5101 --port-udp 5200 --n 100
```

Reinicia el servidor con `--perdida 0.1` y después con `--perdida 0.3`. Ejecuta la medición una vez por sesión. Cada ejecución agrega una fila a `resultados.csv`. La simulación descarta notificaciones UDP de estado de forma aleatoria antes del envío.

En el laboratorio se confirmaron los 100 eventos TCP de cada sesión. Se perdieron 0, 10 y 27 estados UDP respectivamente. Los resultados pueden variar en nuevas ejecuciones.

Para ver el tráfico en Wireshark, selecciona la interfaz de VirtualBox y aplica el filtro `tcp.port == 5100 || tcp.port == 5101 || udp.port == 5200`.
