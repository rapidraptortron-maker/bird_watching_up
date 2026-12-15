from ultralytics import YOLO

def main():
    print("Начинаем обучение классификатора...")
    
    # 1. Загружаем базовую модель для классификации (YOLOv8n-cls)
    # Это не детектор, а именно классификатор картинок
    model = YOLO('yolov8n-cls.pt')
    
    # 2. Запускаем обучение
    # data='my_dataset' - указываем путь к папке с train и val
    # epochs=10 - количество проходов (для 11 картинок хватит и 10)
    # imgsz=224 - размер картинки (стандарт для нейросетей)
    results = model.train(
        data='my_dataset', 
        epochs=20, 
        imgsz=224, 
        project='my_models', 
        name='custom_bird_classifier'
    )
    
    print("\nОбучение завершено!")
    print("Модель сохранена в runs/classify/my_models/custom_bird_classifier-*/weights/best.pt")

if __name__ == '__main__':
    main()