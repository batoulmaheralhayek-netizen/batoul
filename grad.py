import cv2
import asyncio
import winsound
import sounddevice as sd
import numpy as np
import soundfile as sf
import psutil
from datetime import datetime
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes

# ==========================================
# 1. إعدادات الهوية
# ==========================================
OWNER_ID = 8408529936 
TOKEN = '8632692188:AAEhmNz2UM_h--nSTspMcUTEWIYOIPeG6kg'

is_motion_active = False 

# ==========================================
# 2. وظائف النظام
# ==========================================

async def get_report():
    cpu = psutil.cpu_percent()
    bat = psutil.sensors_battery()
    msg = f"📊 حالة الجهاز:\nمعالج: {cpu}%\n"
    if bat: msg += f"بطارية: {bat.percent}%"
    return msg

async def motion_engine(context, chat_id):
    global is_motion_active
    cap = cv2.VideoCapture(0)
    ret, f1 = cap.read()
    while is_motion_active:
        ret, f2 = cap.read()
        if not ret: break
        diff = cv2.absdiff(f1, f2)
        if np.mean(diff) > 15: 
            cv2.imwrite('alert.jpg', f2)
            try:
                await context.bot.send_photo(chat_id=chat_id, photo=open('alert.jpg', 'rb'), caption="🚨 رصد حركة!")
                winsound.Beep(2500, 500)
                await asyncio.sleep(3)
            except: pass
        f1 = f2
        await asyncio.sleep(0.2)
    cap.release()

# ==========================================
# 3. الأوامر وسجل الزوار
# ==========================================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    time_now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n📢 دخول: {user.first_name} | ID: {user.id} | {time_now}")

    if user.id != OWNER_ID:
        await update.message.reply_text("❌ غير مسموح.")
        return

    btns = [
        [InlineKeyboardButton("📹 فيديو", callback_data='v'), InlineKeyboardButton("📸 صورة", callback_data='c')],
        [InlineKeyboardButton("🎤 تسجيل (صوتك الحقيقي)", callback_data='a'), InlineKeyboardButton("📊 الحالة", callback_data='s')],
        [InlineKeyboardButton("🚨 تفعيل الحركة", callback_data='on'), InlineKeyboardButton("⚪ إيقاف", callback_data='off')]
    ]
    await update.message.reply_text("👮 نظام الأمان - نسخة الصوت الخام:", reply_markup=InlineKeyboardMarkup(btns))

async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    global is_motion_active
    query = update.callback_query
    if query.from_user.id != OWNER_ID: return
    await query.answer()

    if query.data == 'v':
        cap = cv2.VideoCapture(0); out = cv2.VideoWriter('v.mp4', cv2.VideoWriter_fourcc(*'mp4v'), 20, (640, 480))
        for _ in range(60):
            r, f = cap.read()
            if r: out.write(f)
        cap.release(); out.release()
        await context.bot.send_video(chat_id=query.message.chat_id, video=open('v.mp4', 'rb'))

    elif query.data == 'c':
        cap = cv2.VideoCapture(0); r, f = cap.read()
        if r:
            cv2.imwrite('c.jpg', f); await context.bot.send_photo(chat_id=query.message.chat_id, photo=open('c.jpg', 'rb'))
        cap.release()

    elif query.data == 'a':
        try:
            await query.message.reply_text("🎤 جاري التسجيل (بدون فلاتر تشويه)...")
            fs = 44100  # رجعنا للتردد العالي عشان النقاء
            duration = 7
            
            # تسجيل "خام" بدون أي معالجة من ويندوز
            rec = sd.rec(int(duration * fs), samplerate=fs, channels=1, dtype='float32', device=2)
            sd.wait()
            
            audio_data = np.squeeze(rec)
            
            # تضخيم بسيط جداً عشان ما يتقطع الصوت
            max_val = np.max(np.abs(audio_data))
            if max_val > 0.001:
                audio_data = audio_data / max_val
            
            # حفظ بصيغة WAV لأنها لا تضغط الصوت ولا تغير النبرة
            sf.write('real_voice.wav', audio_data, fs)
            await context.bot.send_voice(chat_id=query.message.chat_id, voice=open('real_voice.wav', 'rb'))
            
        except Exception as e:
            print(f"❌ خطأ: {e}")
            await query.message.reply_text("⚠️ مشكلة في الصوت.")

    elif query.data == 's':
        await query.message.reply_text(await get_report())

    elif query.data == 'on':
        is_motion_active = True
        asyncio.create_task(motion_engine(context, query.message.chat_id))
        await query.message.reply_text("🚨 مفعل")

    elif query.data == 'off':
        is_motion_active = False
        await query.message.reply_text("⚪ متوقف")

if __name__ == '__main__':
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(CommandHandler('start', start))
    app.add_handler(CallbackQueryHandler(handle))
    print("🚀 البوت يعمل.. سجل الزوار فعال.")
    app.run_polling()