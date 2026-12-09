"""Bot que responde al momento, solo dentro del horario configurado (por defecto 18:00 a 22:00, Monterrey).

Lo ejecuta GitHub Actions todos los días. Lo que escribas fuera de horario se atiende al abrir la ventana
(Telegram guarda los mensajes hasta 24 h).

  python bot_horario.py                 → respeta el horario
  python bot_horario.py --minutos 15    → escucha 15 minutos a cualquier hora (para probar)
"""
import argparse
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from mesa import config
from mesa.comandos import MENU, atender
from mesa.telegram_io import (confirmar_leidos, obtener_mensajes, preparar_polling, publicar_menu,
                              verificar_bot)

ANTICIPO = timedelta(minutes=45)          # si el cron llega temprano, espera a la hora de apertura


def ventana(ahora, minutos=None):
    """Devuelve (inicio, fin) de la escucha, o None si ahora no toca."""
    if minutos:
        return ahora, ahora + timedelta(minutes=min(minutos, 240))
    inicio = ahora.replace(hour=config.HORA_INICIO, minute=0, second=0, microsecond=0)
    fin = inicio.replace(hour=config.HORA_FIN)
    if ahora >= fin or inicio - ahora > ANTICIPO:
        return None
    return max(ahora, inicio), fin


def escuchar(fin, reloj):
    offset = None
    while (restante := (fin - reloj()).total_seconds()) > 0:
        try:
            for actualizacion in obtener_mensajes(offset=offset, espera=max(1, int(min(30, restante)))):
                offset = actualizacion["update_id"] + 1
                try:
                    if "message" in actualizacion:
                        atender(actualizacion["message"])
                except Exception as error:          # solo el tipo: los registros del repo son públicos
                    print(f"⚠️ Error al atender un mensaje: {type(error).__name__}")
                finally:
                    confirmar_leidos(actualizacion["update_id"])
        except (requests.RequestException, RuntimeError) as error:
            print(f"Telegram no respondió ({type(error).__name__}); reintento en 5 s.")
            time.sleep(5)


def main(argumentos=None):
    parser = argparse.ArgumentParser(description="Bot de Telegram por horario")
    parser.add_argument("--minutos", type=int, help="Ignora el horario y escucha N minutos (máximo 240)")
    args = parser.parse_args(argumentos)

    if not config.TELEGRAM_BOT_TOKEN:
        print("ℹ️ Sin TELEGRAM_BOT_TOKEN: nada que hacer.")
        return
    if not config.TELEGRAM_CHAT_ID:
        sys.exit("❌ Falta TELEGRAM_CHAT_ID: por seguridad el bot no atiende a nadie sin él.")

    zona = ZoneInfo(config.ZONA)
    reloj = lambda: datetime.now(zona)                      # noqa: E731
    tramo = ventana(reloj(), args.minutos)
    if tramo is None:
        print("🌙 Fuera de horario. Fin.")
        return
    inicio, fin = tramo
    verificar_bot()
    publicar_menu(MENU)
    time.sleep(max(0, (inicio - reloj()).total_seconds()))
    preparar_polling()
    print(f"✅ Escuchando hasta las {fin:%H:%M} ({config.ZONA}).")
    escuchar(fin, reloj)
    print("👋 Ventana cerrada.")


if __name__ == "__main__":
    main()
