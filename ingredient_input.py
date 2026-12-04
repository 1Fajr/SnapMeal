from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import cv2
from PIL import Image
import requests


@dataclass
class IngredientInputService:
    known_ingredients: List[str] = field(default_factory=list)
    confidence_threshold: float = 0.65
    supported_formats: Tuple[str, ...] = ("JPEG", "JPG", "PNG")

    def capture_from_camera(
        self, save_path: str = "captured_ingredient.jpg", camera_index: int = 0
    ) -> Optional[str]:
        """التقاط صورة مباشرة من الكاميرا وحفظها كملف JPEG"""
        cap = cv2.VideoCapture(camera_index)
        if not cap.isOpened():
            return None

        ret, frame = cap.read()
        cap.release()

        if not ret or frame is None:
            return None

        output_path = Path(save_path)
        cv2.imwrite(str(output_path), frame)
        return str(output_path)

    def upload_from_gallery(self, image_path: str) -> Optional[str]:
        """استقبال صورة مرفوعة من المعرض والتحقق من صحتها وصيغتها (JPEG/PNG)"""
        path = Path(image_path)
        if not path.exists() or not path.is_file():
            return None

        try:
            with Image.open(path) as img:
                img_format = (img.format or "").upper()
                if img_format not in self.supported_formats:
                    return None
                img.verify()
            return str(path)
        except Exception:
            return None

    def send_image_to_vision_api(
        self,
        image_path: str,
        api_url: str,
        api_key: Optional[str] = None,
        timeout: int = 15,
    ) -> Tuple[List[Tuple[str, float]], bool]:
        """
        إرسال الصورة عبر REST API إلى خدمة التعرف البصري بالذكاء الاصطناعي.
        ترجع: (قائمة [(اسم_المكون, نسبة_الثقة)], هل نحتاج Fallback للإدخال اليدوي؟)
        """
        path = Path(image_path)
        if not path.exists() or not path.is_file():
            return [], True

        headers: Dict[str, str] = {}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"

        mime_type = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"

        try:
            with path.open("rb") as img_file:
                files = {"image": (path.name, img_file, mime_type)}
                response = requests.post(
                    api_url, headers=headers, files=files, timeout=timeout
                )
            response.raise_for_status()
            payload: Dict[str, Any] = response.json()

            raw_detections = payload.get("detections", [])
            parsed: List[Tuple[str, float]] = []
            for item in raw_detections:
                name = str(item.get("name", "")).strip()
                conf = float(item.get("confidence", 0.0))
                if name:
                    parsed.append((name, conf))

            if not parsed:
                return [], True
            return parsed, False

        except (requests.RequestException, ValueError, KeyError, TypeError):
            return [], True

    def search_ingredients(self, query: str) -> List[str]:
        """البحث في قائمة المكونات المعروفة"""
        q = query.strip().lower()
        if not q:
            return []
        return [item for item in self.known_ingredients if q in item.lower()]

    def recognize_from_image(
        self, image_path: Optional[str], detections: List[Tuple[str, float]]
    ) -> Tuple[List[str], bool]:
        """
        تحليل نتائج التعرف البصري على الصورة:
        ترجع: (قائمة المكونات المقبولة, هل نحتاج تفعيل الإدخال اليدوي كـ Fallback؟)
        """
        if not image_path or not detections:
            return [], True

        accepted: List[str] = []
        needs_fallback = False

        for name, confidence in detections:
            clean_name = name.strip().lower()
            if confidence >= self.confidence_threshold and clean_name:
                accepted.append(clean_name)
            else:
                needs_fallback = True

        return self._normalize_list(accepted), needs_fallback

    def add_manual_ingredients(
        self, current_list: List[str], manual_items: List[str]
    ) -> List[str]:
        """إضافة مكونات يدوياً أو تعديل القائمة"""
        combined = list(current_list) + [
            item.strip().lower() for item in manual_items if item.strip()
        ]
        return self._normalize_list(combined)

    def remove_ingredient(
        self, current_list: List[str], item_to_remove: str
    ) -> List[str]:
        """حذف مكون من القائمة"""
        target = item_to_remove.strip().lower()
        return [item for item in current_list if item.lower() != target]

    def _normalize_list(self, items: List[str]) -> List[str]:
        seen = set()
        result: List[str] = []
        for item in items:
            cleaned = " ".join(item.strip().lower().split())
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                result.append(cleaned)
        return result 
