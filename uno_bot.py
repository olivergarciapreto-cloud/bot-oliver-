
import os
import random
import asyncio
from telegram import Update
from telegram.ext import Application, MessageHandler, filters, ContextTypes

TOKEN = os.environ.get("TOKEN")
salas = {}

COLORES = ["rojo", "azul", "verde", "amarillo"]
VALORES = ["0","1","2","3","4","5","6","7","8","9","salta","reversa","+2"]

def crear_mazo():
    mazo = []
    for c in COLORES:
        for v in VALORES:
            mazo.append((c, v))
            if v != "0":
                mazo.append((c, v))
    for _ in range(4):
        mazo.append(("negro", "+4"))
        mazo.append(("negro", "cambia"))
    random.shuffle(mazo)
    return mazo

def repartir(chat_id):
    sala = salas[chat_id]
    sala["mazo"] = crear_mazo()
    sala["manos"] = {}
    for uid in sala["players"]:
        sala["manos"][uid] = [sala["mazo"].pop() for _ in range(7)]
    sala["descarte"] = [sala["mazo"].pop()]
    sala["color_activo"] = sala["descarte"][-1][0]
    sala["sentido"] = 1
    sala["uno_dicho"] = {}

def puede_jugar(carta, descarte, color_activo):
    c, v = carta
    dc, dv = descarte
    return c == "negro" or c == color_activo or v == dv

def aplicar_efecto(sala, carta):
    c, v = carta
    n = len(sala["players"])
    if v == "salta":
        sala["turno"] = (sala["turno"] + sala["sentido"]) % n
    elif v == "reversa":
        sala["sentido"] *= -1
    elif v == "+2":
        sig = (sala["turno"] + sala["sentido"]) % n
        sig_uid = sala["players"][sig]
        for _ in range(2):
            if not sala["mazo"]:
                sala["mazo"] = crear_mazo()
            sala["manos"][sig_uid].append(sala["mazo"].pop())
        sala["turno"] = sig
    elif v == "+4":
        sig = (sala["turno"] + sala["sentido"]) % n
        sig_uid = sala["players"][sig]
        for _ in range(4):
            if not sala["mazo"]:
                sala["mazo"] = crear_mazo()
            sala["manos"][sig_uid].append(sala["mazo"].pop())
        sala["turno"] = sig
        sala["color_activo"] = random.choice(COLORES)
    elif v == "cambia":
        sala["color_activo"] = random.choice(COLORES)

async def mostrar_mano(chat_id, context, uid):
    sala = salas.get(chat_id)
    if not sala:
        return
    mano = sala["manos"].get(uid, [])
    texto = "Tus cartas:\n" + "\n".join(f"- {c} {v}" for c, v in mano)
    try:
        await context.bot.send_message(chat_id=uid, text=texto)
    except Exception:
        if not sala.get("aviso_privado"):
            sala["aviso_privado"] = True
            await context.bot.send_message(
                chat_id=chat_id,
                text="Un jugador debe escribir /start al bot para ver sus cartas."
            )

async def temporizador(chat_id, context):
    try:
        await asyncio.sleep(60)
        sala = salas.get(chat_id)
        if not sala or not sala["activa"]:
            return
        sala["turno"] = (sala["turno"] + sala["sentido"]) % len(sala["players"])
        uid = sala["players"][sala["turno"]]
        await context.bot.send_message(chat_id=chat_id, text=f"Turno de: {uid}")
        await mostrar_mano(chat_id, context, uid)
        sala["tarea"] = asyncio.create_task(temporizador(chat_id, context))
    except asyncio.CancelledError:
        return

async def espera_sala(chat_id, context):
    try:
        await asyncio.sleep(120)
        sala = salas.get(chat_id)
        if not sala or sala["activa"]:
            return
        if len(sala["players"]) >= 2:
            await iniciar_juego(chat_id, context, aviso="⏰ Se acabó el tiempo. ¡Iniciando partida!")
        else:
            del salas[chat_id]
            await context.bot.send_message(
                chat_id=chat_id,
                text="⏰ Se acabó el tiempo y no hubo 2 jugadores. Sala cancelada."
            )
    except asyncio.CancelledError:
        return

async def iniciar_juego(chat_id, context, aviso=""):
    sala = salas.get(chat_id)
    if not sala:
        return
    if sala.get("tarea_espera"):
        sala["tarea_espera"].cancel()
        sala["tarea_espera"] = None
    if sala.get("tarea"):
        sala["tarea"].cancel()
    repartir(chat_id)
    sala["activa"] = True
    sala["turno"] = 0
    texto = ""
    if aviso:
        texto += aviso + "\n"
    texto += f"¡Partida iniciada! Turno de: {sala['players'][0]}"
    await context.bot.send_message(chat_id=chat_id, text=texto)
    await mostrar_mano(chat_id, context, sala["players"][0])
    sala["tarea"] = asyncio.create_task(temporizador(chat_id, context))

async def manejar_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    txt = update.message.text.lower().strip()
    chat_id = update.effective_chat.id
    uid = update.effective_user.id

    if txt == "/start":
        await update.message.reply_text("¡Hola! Ya puedes recibir tus cartas por privado.")
        return

    if txt == "#uno create":
        if chat_id in salas:
            await update.message.reply_text("Ya hay sala.")
            return
        salas[chat_id] = {"players": [uid], "turno": 0, "manos": {}, "mazo": [],
                          "tarea": None, "tarea_espera": None, "descarte": [],
                          "color_activo": None, "sentido": 1, "uno_dicho": {},
                          "activa": False, "aviso_privado": False}
        await update.message.reply_text(
            "Sala creada. Tienen 2 minutos para unirse con #uno join.\n"
            "Jugadores: 1/10"
        )
        salas[chat_id]["tarea_espera"] = asyncio.create_task(
            espera_sala(chat_id, context)
        )
        return

    if txt == "#uno join":
        sala = salas.get(chat_id)
        if not sala:
            await update.message.reply_text("No hay sala.")
            return
        if uid in sala["players"]:
            await update.message.reply_text("Ya estás dentro.")
            return
        if len(sala["players"]) >= 10:
            await update.message.reply_text("Sala llena.")
            return
        if sala["activa"]:
            await update.message.reply_text("Partida ya iniciada.")
            return
        sala["players"].append(uid)
        await update.message.reply_text(f"Jugadores: {len(sala['players'])}/10")
        return

    if txt == "#uno start":
        sala = salas.get(chat_id)
        if not sala or len(sala["players"]) < 2:
            await update.message.reply_text("Necesitas al menos 2 jugadores.")
            return
        if sala["activa"]:
            await update.message.reply_text("Ya está activa.")
            return
        await iniciar_juego(chat_id, context)
        return

    if txt.startswith("#uno play"):
        sala = salas.get(chat_id)
        if not sala or not sala["activa"]:
            await update.message.reply_text("No hay partida.")
            return
        if uid != sala["players"][sala["turno"]]:
            await update.message.reply_text("No es tu turno.")
            return
        partes = txt.split()
        if len(partes) != 3:
            await update.message.reply_text("Formato: #uno play rojo 5")
            return
        color, valor = partes[1], partes[2]
        if color not in COLORES + ["negro"] or valor not in VALORES + ["+4", "cambia"]:
            await update.message.reply_text("Carta inválida.")
            return
        carta = (color, valor)
        mano = sala["manos"][uid]
        if carta not in mano:
            await update.message.reply_text("No tienes esa carta.")
            return
        if not puede_jugar(carta, sala["descarte"][-1], sala["color_activo"]):
            await update.message.reply_text("No se puede jugar esa carta.")
            return
        mano.remove(carta)
        sala["descarte"].append(carta)
        if color != "negro":
            sala["color_activo"] = color
        aplicar_efecto(sala, carta)
        if len(mano) == 1:
            sala["uno_dicho"][uid] = False
            await update.message.reply_text(f"{uid} tiene 1 carta. Escribe #uno.")
        if len(mano) == 0:
            sala["activa"] = False
            if sala.get("tarea"):
                sala["tarea"].cancel()
            await update.message.reply_text(f"¡{uid} ganó!")
            return
        sala["turno"] = (sala["turno"] + sala["sentido"]) % len(sala["players"])
        sig = sala["players"][sala["turno"]]
        await update.message.reply_text(f"Turno de: {sig}")
        await mostrar_mano(chat_id, context, sig)
        if sala.get("tarea"):
            sala["tarea"].cancel()
        sala["tarea"] = asyncio.create_task(temporizador(chat_id, context))
        return

    if txt == "#uno robar":
        sala = salas.get(chat_id)
        if not sala or not sala["activa"]:
            await update.message.reply_text("No hay partida.")
            return
        if uid != sala["players"][sala["turno"]]:
            await update.message.reply_text("No es tu turno.")
            return
        if not sala["mazo"]:
            sala["mazo"] = crear_mazo()
        sala["manos"][uid].append(sala["mazo"].pop())
        await update.message.reply_text("Robaste una carta.")
        await mostrar_mano(chat_id, context, uid)
        if sala.get("tarea"):
            sala["tarea"].cancel()
        sala["tarea"] = asyncio.create_task(temporizador(chat_id, context))
        return

    if txt == "#uno":
        sala = salas.get(chat_id)
        if not sala or not sala["activa"]:
            return
        if len(sala["manos"].get(uid, [])) == 1 and not sala["uno_dicho"].get(uid):
            sala["uno_dicho"][uid] = True
            await update.message.reply_text(f"{uid} dijo UNO.")
        return

def main():
    PORT = int(os.environ.get("PORT", 8080))
    URL = os.environ.get("RENDER_EXTERNAL_URL")

    app = Application.builder().token(TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, manejar_texto))

    if URL:
        async def run():
            await app.bot.set_webhook(f"{URL}/{TOKEN}")
            await app.run_webhook(
                listen="0.0.0.0",
                port=PORT,
                url_path=TOKEN,
                webhook_url=f"{URL}/{TOKEN}"
            )
        asyncio.run(run())
    else:
        app.run_polling()

if __name__ == "__main__":
    main()        
