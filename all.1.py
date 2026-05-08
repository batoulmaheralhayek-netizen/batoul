import cv2
import asyncio
import sqlite3
import os
import numpy as np
from datetime import datetime
from ultralytics import YOLO
import edge_tts
import pygame
import pyttsx3
from telegram import Update
from telegram.ext import ApplicationBuilder

# ==========================================
# 1. الإعدادات الأساسية
# ==========================================
OWNER_ID = 8408529936 
TOKEN = '8632692188:AAEhmNz2UM_h--nSTspMcUTEWIYOIPeG6kg'
MODEL_PATH = r'C:\Users\lenovo\Downloads\best (1).pt'
DB_NAME = 'smart_home.db'

# تحميل موديل الفيديو (Haar Cascade) للوجوه غير المعروفة
# OpenCV يأتي بملفات جاهزة، نستخدم المسار المباشر لها
FACE_CASCADE = cv2.CascadeClassifier(cv2.data.haarcascades + 'haarcascade_frontalface_default.xml')

# لمنع تكرار الإشعارات بسرعة
last_notified = {}

# ==========================================
# 2. وظائف الصوت (نظام الترحيب)
# ==========================================

def play_offline(text):
    """تشغيل الصوت في حال انقطاع الإنترنت أو فشل السحابة"""
    try:
        engine = pyttsx3.init()
        voices = engine.getProperty('voices')
        for voice in voices:
            if "Arabic" in voice.name or "ar" in voice.id:
                engine.setProperty('voice', voice.id)
                break
        engine.say(text)
        engine.runAndWait()
    except Exception as e:
        print(f"⚠️ خطأ في الصوت الاحتياطي: {e}")

async def play_voice(text):
    """توليد وتشغيل صوت الترحيب الذكي"""
    voice = "ar-EG-ShakirNeural" 
    output_file = "welcome_voice.mp3"
    try:
        if os.path.exists(output_file):
            try: os.remove(output_file)
            except: pass

        communicate = edge_tts.Communicate(text, voice)
        await communicate.save(output_file)
        
        if os.path.exists(output_file) and os.path.getsize(output_file) > 0:
            pygame.mixer.init()
            pygame.mixer.music.load(output_file)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                await asyncio.sleep(0.1)
            pygame.mixer.music.unload()
            pygame.mixer.quit()
            try: os.remove(output_file)
            except: pass
        else:
            raise Exception("فشل توليد ملف الصوت")
    except Exception as e:
        print(f"📢 تحويل للصوت المحلي: {e}")
        play_offline(text)

# ==========================================
# 3. قاعدة البيانات (إعداد الجدول)
# ==========================================

def setup_database():
    """إنشاء الجدول وإضافة الأشخاص لضمان عدم حدوث خطأ no such table"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS residents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            first_name TEXT,
            last_name TEXT,
            phone TEXT,
            last_seen TEXT,
            note_for_owner TEXT,
            welcome_msg TEXT
        )
    ''')
    
    # التأكد من وجود بيانات أساسية
    cursor.execute("SELECT COUNT(*) FROM residents")
    if cursor.fetchone()[0] == 0:
        users = [
            ('mohamed', 'الحايك', '0501112233', '2026-04-20 09:00 AM', 
             'ملاحظة مخفية', 'أهلاً بك يا سيد محمد الحايك، تفضل بالدخول.'),
            ('abo amar', 'شيتي', '0554445566', '2026-04-18 05:30 PM', 
             'ملاحظة مخفية', 'مرحباً بك يا سيد أبو عمار، البيت بيتك.')
        ]
        cursor.executemany('INSERT INTO residents (first_name, last_name, phone, last_seen, note_for_owner, welcome_msg) VALUES (?,?,?,?,?,?)', users)
        conn.commit()
    conn.close()
    print("✅ تم إعداد قاعدة البيانات بنجاح.")

# ==========================================
# 4. معالجة الرصد والتلغرام
# ==========================================

async def process_detection(name, frame, app, is_known=True):
    global last_notified
    now = datetime.now()
    clean_name = name.strip().lower()
    
    # منع التكرار (إشعار كل 60 ثانية)
    if clean_name in last_notified and (now - last_notified[clean_name]).total_seconds() < 60:
        return

    last_notified[clean_name] = now
    photo_path = f"alert_{clean_name}.jpg"
    cv2.imwrite(photo_path, frame)

    if is_known:
        # البحث في قاعدة البيانات للأشخاص المعروفين
        conn = sqlite3.connect(DB_NAME)
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM residents WHERE first_name = ? COLLATE NOCASE", (clean_name,))
        person = cursor.fetchone()
        conn.close()

        if person:
            caption_msg = (
                f"👤 **تم رصد شخص معروف:** {person[1]} {person[2]}\n"
                f"📞 **رقم الهاتف:** {person[3]}\n"
                f"🕒 **آخر ظهور:** {person[4]}"
            )
            welcome_text = person[6]
        else:
            return # في حال لم يوجد بالجدول رغم تعرف يولو عليه
    else:
        # في حال الوجه غير المعروف (Haar Cascade)
        caption_msg = "⚠️ **تنبيه أمني:** تم رصد شخص غير معروف عند الباب!"
        welcome_text = "تنبيه، يوجد شخص غير معروف بالخارج"

    try:
        await app.bot.send_photo(
            chat_id=OWNER_ID, 
            photo=open(photo_path, 'rb'), 
            caption=caption_msg,
            parse_mode='Markdown'
        )
        print(f"📨 تم إرسال تنبيه تلغرام: {clean_name}")
    except Exception as e:
        print(f"❌ خطأ تلغرام: {e}")

    # تشغيل الترحيب الصوتي
    await play_voice(welcome_text)

# ==========================================
# 5. تشغيل النظام الرئيسي
# ==========================================

async def start_camera_system():
    # إعداد تطبيق التلغرام والنموذج
    app = ApplicationBuilder().token(TOKEN).build()
    model = YOLO(MODEL_PATH)
    cap = cv2.VideoCapture(0)
    
    print("🏠 نظام المنزل الذكي قيد التشغيل...")

    try:
        while True:
            ret, frame = cap.read()
            if not ret: break

            known_detected = False
            results = model(frame)[0]

            # المرحلة الأولى: محاولة التعرف عبر YOLO (الأشخاص المدربين)
            for result in results.boxes.data.tolist():
                x1, y1, x2, y2, score, class_id = result
                if score > 0.85:
                    known_detected = True
                    class_name = results.names[int(class_id)]
                    
                    # رسم مربع أخضر للمعروفين
                    cv2.rectangle(frame, (int(x1), int(y1)), (int(x2), int(y2)), (0, 255, 0), 2)
                    cv2.putText(frame, f"Known: {class_name}", (int(x1), int(y1)-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)
                    
                    # معالجة التنبيه
                    await process_detection(class_name, frame, app, is_known=True)

            # المرحلة الثانية: إذا لم تجد YOLO أحداً، ابحث عن وجوه غير معروفة (طريقة الفيديو)
            if not known_detected:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                # استخدام Haar Cascade للبحث عن أي وجه
                faces = FACE_CASCADE.detectMultiScale(gray, 1.1, 5)
                
                for (x, y, w, h) in faces:
                    # رسم مربع أحمر للغرباء
                    cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 0, 255), 2)
                    cv2.putText(frame, "Unknown Person", (x, y-10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2)
                    
                    # إرسال تنبيه "شخص غير معروف"
                    await process_detection("unknown", frame, app, is_known=False)

            # عرض الكاميرا
            cv2.imshow('Smart Home Monitoring System', frame)
            
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()

if __name__ == "__main__":
    # أهم خطوة: إنشاء قاعدة البيانات قبل بدء الحلقة البرمجية
    setup_database()
    
    try:
        asyncio.run(start_camera_system())
    except KeyboardInterrupt:
        print("\n🛑 تم إيقاف النظام يدوياً.")