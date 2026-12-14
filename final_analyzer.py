import os
import cv2
from pathlib import Path
from ultralytics import YOLO

# 1. Загружаем две модели
detector = YOLO("yolov8n.pt")  # Ищет птиц (детектор)
# Убедитесь, что путь к best.pt правильный (проверьте в папке runs)
classifier = YOLO("runs/classify/my_models/custom_bird_classifier/weights/best.pt") 

# 2. Словарь для перевода названий классов на русский
translations = {
    "tit": "Синица",
    # "sparrow": "Воробей",
    # "pigeon": "Голубь",
}

def analyze_full(video_path):
    print(f"\nАнализируем: {video_path.name}...")
    
    cap = cv2.VideoCapture(str(video_path))
    frame_count = 0
    found_species = set()
    
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        
        frame_count += 1
        # Анализируем каждый 15-й кадр для скорости
        if frame_count % 15 != 0:
            continue
            
        # Шаг 1: Ищем птицу на кадре
        results = detector(frame, verbose=False)
        
        for r in results:
            for box in r.boxes:
                if int(box.cls) == 14: # Класс 14 - птица
                    # Шаг 2: Вырезаем птицу
                    x1, y1, x2, y2 = map(int, box.xyxy[0])
                    bird_crop = frame[y1:y2, x1:x2]
                    
                    if bird_crop.size == 0:
                        continue

                    # Шаг 3: Отправляем вырезку в классификатор
                    cls_results = classifier(bird_crop, verbose=False)
                    
                    top1 = cls_results[0].probs.top1
                    top1_conf = cls_results[0].probs.top1conf.item()
                    class_name = cls_results[0].names[top1]
                    
                    # Если уверенность классификатора выше 0.5
                    if top1_conf > 0.5:
                        found_species.add(class_name)
    
    cap.release()
    
    # 4. Выводим красивый результат с переводом
    if not found_species:
        print(f"  ❌ ПТИЦ НЕ НАЙДЕНО")
    else:
        # Переводим каждое найденное название через словарь
        translated_species = [translations.get(sp, sp) for sp in found_species]
        final_species_str = ', '.join(translated_species)
        print(f"  ✅ ЕСТЬ ПТИЦА! Вид: {final_species_str}")


# --- Запускаем анализ по всем видео в папке data ---
if __name__ == "__main__":
    video_folder = Path("./data")
    video_files = list(video_folder.glob("*.AVI")) + list(video_folder.glob("*.mp4"))
    
    if not video_files:
        print("В папке data не найдено видеофайлов!")
    else:
        print(f"Найдено видео: {len(video_files)}. Начинаем обработку...\n")
        for video_file in video_files:
            analyze_full(video_file)