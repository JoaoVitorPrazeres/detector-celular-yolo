import datetime
import time

import cv2
from ultralytics import YOLO

from .config import Settings
from .samba import SambaUploader


class PhoneDetector:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.model = YOLO(settings.model_path)
        self.running = False

        class_names = getattr(self.model, "names", {})
        if isinstance(class_names, dict):
            phone_names = [
                class_id
                for class_id, name in class_names.items()
                if str(name).lower() in {"cell phone", "cellphone", "mobile phone"}
            ]
        else:
            phone_names = [
                class_id
                for class_id, name in enumerate(class_names)
                if str(name).lower() in {"cell phone", "cellphone", "mobile phone"}
            ]
        self.phone_class_ids = set(phone_names) or {67}

    def run(self) -> None:
        uploader = SambaUploader(self.settings)
        capture = cv2.VideoCapture(self.settings.camera_index)
        capture.set(cv2.CAP_PROP_FRAME_WIDTH, self.settings.frame_width)
        capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self.settings.frame_height)
        capture.set(cv2.CAP_PROP_FPS, self.settings.fps)

        if not capture.isOpened():
            capture.release()
            raise RuntimeError(
                f"Não foi possível abrir a câmera {self.settings.camera_index}."
            )

        self.running = True
        last_capture = 0.0

        try:
            while self.running:
                success, frame = capture.read()
                if not success:
                    raise RuntimeError("Não foi possível capturar um quadro da câmera.")

                phone_detected = False
                results = self.model(
                    frame,
                    imgsz=self.settings.inference_size,
                    conf=self.settings.confidence,
                    verbose=False,
                )

                for result in results:
                    for box in result.boxes:
                        class_id = int(box.cls.item())
                        confidence = float(box.conf.item())
                        if class_id not in self.phone_class_ids:
                            continue

                        x1, y1, x2, y2 = box.xyxy[0].cpu().numpy()
                        label = f"Celular: {confidence * 100:.2f}%"
                        cv2.rectangle(
                            frame,
                            (int(x1), int(y1)),
                            (int(x2), int(y2)),
                            (0, 255, 0),
                            2,
                        )
                        cv2.putText(
                            frame,
                            label,
                            (int(x1), max(20, int(y1) - 10)),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.5,
                            (0, 255, 0),
                            2,
                        )
                        phone_detected = True

                now = time.monotonic()
                if (
                    phone_detected
                    and now - last_capture >= self.settings.capture_interval_seconds
                ):
                    timestamp = datetime.datetime.now().strftime(
                        "%Y-%m-%d_%H-%M-%S"
                    )
                    filename = f"celular_detectado_{timestamp}.jpg"
                    cv2.putText(
                        frame,
                        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                        (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (255, 255, 255),
                        2,
                    )

                    encoded, buffer = cv2.imencode(".jpg", frame)
                    if not encoded:
                        raise RuntimeError("Não foi possível codificar o quadro.")

                    remote_path = uploader.upload(filename, buffer.tobytes())
                    last_capture = now
                    print(f"Imagem salva no Samba: {remote_path}")

                cv2.imshow("Detecção de Celulares", frame)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
        finally:
            self.running = False
            capture.release()
            cv2.destroyAllWindows()

    def stop(self) -> None:
        self.running = False
