
"""
BTC Trading Telegram Bot
Bot de alertas y monitoreo para trading automatizado
"""

import logging
import asyncio
from datetime import datetime, timedelta
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler, 
    ContextTypes, JobQueue
)
import pandas as pd
import numpy as np
from binance.client import Client
import os
from dotenv import load_dotenv

load_dotenv()

# Configuración
TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
CHAT_ID = os.getenv('TELEGRAM_CHAT_ID')
BINANCE_API_KEY = os.getenv('BINANCE_API_KEY')
BINANCE_API_SECRET = os.getenv('BINANCE_API_SECRET')

# Logging
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

# Estado global
user_positions = {}  # {chat_id: {'entry': 69400, 'size': 0.1, 'type': 'LONG'}}
price_alerts = {}    # {chat_id: [65000, 70000, 75000]}
last_signal = None

class TradingAnalyzer:
    def __init__(self):
        self.client = Client(BINANCE_API_KEY, BINANCE_API_SECRET)

    def get_signal(self):
        """Obtener señal actual (simplificado)"""
        try:
            # Obtener datos
            klines = self.client.get_klines(
                symbol='BTCUSDT', interval='1h', limit=100
            )
            df = pd.DataFrame(klines, columns=[
                'timestamp', 'open', 'high', 'low', 'close', 'volume',
                'close_time', 'quote_volume', 'trades', 
                'taker_buy_base', 'taker_buy_quote', 'ignore'
            ])
            df['close'] = pd.to_numeric(df['close'])
            df['volume'] = pd.to_numeric(df['volume'])

            # Indicadores básicos
            df['sma_20'] = df['close'].rolling(20).mean()
            df['sma_50'] = df['close'].rolling(50).mean()

            last = df.iloc[-1]
            price = last['close']

            # Score simple
            score = 50
            if price > last['sma_20']:
                score += 10
            if price > last['sma_50']:
                score += 10
            if df['volume'].iloc[-1] > df['volume'].rolling(20).mean().iloc[-1]:
                score += 10

            # Determinar señal
            if score >= 70:
                signal = "🟢 FUERTE COMPRA"
            elif score >= 55:
                signal = "🟡 COMPRA MODERADA"
            elif score >= 45:
                signal = "⚪ NEUTRAL"
            elif score >= 30:
                signal = "🟠 VENTA MODERADA"
            else:
                signal = "🔴 FUERTE VENTA"

            return {
                'signal': signal,
                'score': score,
                'price': price,
                'timestamp': datetime.now()
            }
        except Exception as e:
            logger.error(f"Error en análisis: {e}")
            return None

analyzer = TradingAnalyzer()

# Handlers de comandos
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Comando /start"""
    welcome_text = """
🤖 *BTC Trading Bot*

Bienvenido al sistema automatizado de trading.

*Comandos disponibles:*
/status - Ver estado actual del mercado
/position - Registrar tu posición
/alerts - Configurar alertas de precio
/signal - Ver señal actual
/profit - Calcular P&L de tu posición
/panic - Cerrar todo (emergency)
/help - Ayuda completa

⚠️ *Disclaimer:* Este bot es para información únicamente. 
El trading conlleva riesgos.
    """
    await update.message.reply_text(welcome_text, parse_mode='Markdown')

async def status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ver estado actual"""
    signal = analyzer.get_signal()
    if not signal:
        await update.message.reply_text("❌ Error obteniendo datos")
        return

    chat_id = update.effective_chat.id
    position = user_positions.get(chat_id)

    text = f"""
📊 *ESTADO ACTUAL BTC/USDT*

💰 Precio: `${signal['price']:,.2f}`
🎯 Señal: {signal['signal']}
📈 Score: {signal['score']}/100
⏰ Actualizado: {signal['timestamp'].strftime('%H:%M:%S')}
"""

    if position:
        pnl = ((signal['price'] - position['entry']) / position['entry']) * 100
        pnl_emoji = "🟢" if pnl > 0 else "🔴"
        text += f"""
📍 *TU POSICIÓN:*
Tipo: {position['type']}
Entrada: `${position['entry']:,.2f}`
Tamaño: {position['size']} BTC
P&L: {pnl_emoji} {pnl:+.2f}%
"""

    await update.message.reply_text(text, parse_mode='Markdown')

async def position(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Registrar posición"""
    try:
        if len(context.args) != 3:
            await update.message.reply_text(
                "Uso: /position <LONG/SHORT> <precio_entrada> <tamaño_BTC>\n"
                "Ejemplo: /position LONG 69400 0.1"
            )
            return

        pos_type = context.args[0].upper()
        entry = float(context.args[1])
        size = float(context.args[2])

        chat_id = update.effective_chat.id
        user_positions[chat_id] = {
            'type': pos_type,
            'entry': entry,
            'size': size,
            'time': datetime.now()
        }

        await update.message.reply_text(
            f"✅ Posición registrada:\n"
            f"{pos_type} {size} BTC @ ${entry:,.2f}"
        )

    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def alerts(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Configurar alertas"""
    try:
        if not context.args:
            # Mostrar alertas actuales
            chat_id = update.effective_chat.id
            alerts = price_alerts.get(chat_id, [])
            if alerts:
                text = "🔔 *Alertas configuradas:*\n"
                for price in sorted(alerts):
                    text += f"• ${price:,.0f}\n"
            else:
                text = "No hay alertas. Usa: /alerts 65000 70000 75000"
            await update.message.reply_text(text, parse_mode='Markdown')
            return

        # Configurar nuevas alertas
        chat_id = update.effective_chat.id
        new_alerts = [float(p) for p in context.args]
        price_alerts[chat_id] = new_alerts

        text = "🔔 *Alertas configuradas:*\n"
        for price in sorted(new_alerts):
            text += f"• ${price:,.0f}\n"

        await update.message.reply_text(text, parse_mode='Markdown')

    except Exception as e:
        await update.message.reply_text(f"❌ Error: {str(e)}")

async def signal(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ver señal detallada"""
    sig = analyzer.get_signal()
    if not sig:
        await update.message.reply_text("❌ Error obteniendo señal")
        return

    price = sig['price']

    # Calcular niveles
    atr = price * 0.02  # Aproximado 2%

    if 'COMPRA' in sig['signal']:
        sl = price - (2 * atr)
        tp1 = price + (2 * atr)
        tp2 = price + (4 * atr)
        tp3 = price + (6 * atr)
        action = "LONG"
    else:
        sl = price + (2 * atr)
        tp1 = price - (2 * atr)
        tp2 = price - (4 * atr)
        tp3 = price - (6 * atr)
        action = "SHORT"

    text = f"""
🎯 *SEÑAL DE TRADING*

{sig['signal']}
Score: {sig['score']}/100
Precio: `${price:,.2f}`

📍 *NIVELES {action}:*
Entrada: `${price:,.2f}`
Stop Loss: `${sl:,.2f}` ({((sl/price)-1)*100:+.1f}%)
TP1: `${tp1:,.2f}` ({((tp1/price)-1)*100:+.1f}%)
TP2: `${tp2:,.2f}` ({((tp2/price)-1)*100:+.1f}%)
TP3: `${tp3:,.2f}` ({((tp3/price)-1)*100:+.1f}%)

⏱️ Timeframe: 1H - 4H
"""
    await update.message.reply_text(text, parse_mode='Markdown')

async def profit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Calcular P&L"""
    chat_id = update.effective_chat.id
    position = user_positions.get(chat_id)

    if not position:
        await update.message.reply_text("No tienes posición registrada. Usa /position")
        return

    signal = analyzer.get_signal()
    if not signal:
        await update.message.reply_text("Error obteniendo precio actual")
        return

    current = signal['price']
    entry = position['entry']
    size = position['size']

    pnl_pct = ((current - entry) / entry) * 100
    pnl_usd = (current - entry) * size

    emoji = "🟢" if pnl_pct > 0 else "🔴"

    text = f"""
💰 *P&L DE TU POSICIÓN*

{position['type']} {size} BTC
Entrada: `${entry:,.2f}`
Actual: `${current:,.2f}`

{emoji} P&L: {pnl_pct:+.2f}%
{emoji} USD: ${pnl_usd:+,.2f}
"""
    await update.message.reply_text(text, parse_mode='Markdown')

async def panic(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Emergency stop"""
    keyboard = [
        [InlineKeyboardButton("🚨 SÍ, CERRAR TODO", callback_data='panic_confirm')],
        [InlineKeyboardButton("❌ Cancelar", callback_data='panic_cancel')]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)

    await update.message.reply_text(
        "⚠️ *¿ESTÁS SEGURO?*\n\n"
        "Esto simulará el cierre de todas las posiciones.",
        parse_mode='Markdown',
        reply_markup=reply_markup
    )

async def panic_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    if query.data == 'panic_confirm':
        await query.edit_message_text(
            "🚨 *EMERGENCY STOP ACTIVADO*\n\n"
            "Todas las posiciones deberían cerrarse.\n"
            "Revisa tu exchange manualmente.",
            parse_mode='Markdown'
        )
    else:
        await query.edit_message_text("✅ Cancelado")

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Ayuda completa"""
    help_text = """
📖 *AYUDA DEL BOT*

*/start* - Iniciar bot
*/status* - Estado del mercado y tu posición
*/position* - Registrar tu posición
  Ej: /position LONG 69400 0.1
*/alerts* - Configurar alertas de precio
  Ej: /alerts 65000 70000 75000
*/signal* - Señal de trading completa
*/profit* - Calcular P&L de tu posición
*/panic* - Emergency stop
*/help* - Este mensaje

💡 *Consejos:*
• Configura alertas en niveles clave
• Revisa /status cada 4-6 horas
• No operes sobre señales <55 score
    """
    await update.message.reply_text(help_text, parse_mode='Markdown')

# Jobs periódicos
async def check_price_alerts(context: ContextTypes.DEFAULT_TYPE):
    """Verificar alertas de precio"""
    try:
        signal = analyzer.get_signal()
        if not signal:
            return

        current_price = signal['price']

        for chat_id, alerts in price_alerts.items():
            for alert_price in alerts:
                # Verificar si el precio cruzó la alerta (±1%)
                if abs(current_price - alert_price) / alert_price < 0.01:
                    await context.bot.send_message(
                        chat_id=chat_id,
                        text=f"🔔 *ALERTA DE PRECIO*\n\n"
                             f"BTC alcanzó ${alert_price:,.0f}\n"
                             f"Precio actual: `${current_price:,.2f}`,
                        parse_mode='Markdown'
                    )
                    # Remover alerta activada
                    price_alerts[chat_id].remove(alert_price)

    except Exception as e:
        logger.error(f"Error en alertas: {e}")

async def periodic_signal_check(context: ContextTypes.DEFAULT_TYPE):
    """Verificar señales periódicamente"""
    try:
        signal = analyzer.get_signal()
        if not signal:
            return

        global last_signal

        # Solo notificar si hay cambio significativo
        if last_signal and abs(signal['score'] - last_signal['score']) < 15:
            return

        last_signal = signal

        # Notificar si es señal fuerte
        if signal['score'] >= 70 or signal['score'] <= 30:
            for chat_id in user_positions.keys():
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=f"🚨 *SEÑAL FUERTE*\n\n"
                         f"{signal['signal']}\n"
                         f"Score: {signal['score']}/100\n"
                         f"Precio: `${signal['price']:,.2f}`\n\n"
                         f"Usa /signal para detalles",
                    parse_mode='Markdown'
                )

    except Exception as e:
        logger.error(f"Error en check periódico: {e}")

# Main
def main():
    """Iniciar bot"""
    application = Application.builder().token(TELEGRAM_TOKEN).build()

    # Handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("status", status))
    application.add_handler(CommandHandler("position", position))
    application.add_handler(CommandHandler("alerts", alerts))
    application.add_handler(CommandHandler("signal", signal))
    application.add_handler(CommandHandler("profit", profit))
    application.add_handler(CommandHandler("panic", panic))
    application.add_handler(CommandHandler("help", help_command))
    application.add_handler(CallbackQueryHandler(panic_callback, pattern='^panic_'))

    # Jobs periódicos
    job_queue = application.job_queue
    job_queue.run_repeating(check_price_alerts, interval=60, first=10)  # Cada minuto
    job_queue.run_repeating(periodic_signal_check, interval=300, first=30)  # Cada 5 min

    # Iniciar
    print("🤖 Bot iniciado. Presiona Ctrl+C para detener.")
    application.run_polling()

if __name__ == '__main__':
    main()