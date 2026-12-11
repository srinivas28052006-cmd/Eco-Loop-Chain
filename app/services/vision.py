"""Waste photo classification with ONNX Runtime.

Expects models/waste_classifier.onnx + models/waste_labels.json (train with
notebooks/train_waste_classifier.ipynb on free Colab). If the model is missing or
uncertain the UI asks the user to confirm the category manually."""
import io
import json

import numpy as np
from PIL import Image

from app import config

MVP_MAP = {"cardboard": "Paper and cardboard", "paper": "Paper and cardboard", "metal": "Metal", "plastic": "Plastic",
           "textile trash": "Textile", "textile": "Textile", "wood": "Wood"}
_session = None
_labels = None


def _load():
    global _session, _labels
    if _session is not None:
        return True
    model = config.MODEL_DIR / "waste_classifier.onnx"
    labels = config.MODEL_DIR / "waste_labels.json"
    if not model.exists() or not labels.exists():
        return False
    try:
        import onnxruntime as ort
        _session = ort.InferenceSession(str(model), providers=["CPUExecutionProvider"])
        _labels = json.loads(labels.read_text())
        return True
    except Exception:
        _session = None
        return False


def available() -> bool:
    return _load()


def classify(image_bytes: bytes) -> dict:
    try:
        img = Image.open(io.BytesIO(image_bytes)).convert("RGB").resize((224, 224))
    except Exception:
        return {"available": available(), "category": None, "confidence": 0.0, "needs_confirmation": True,
                "message": "Could not read the image. Please choose the category manually."}
    if not _load():
        return {"available": False, "category": None, "confidence": 0.0, "needs_confirmation": True,
                "message": "Vision model not installed. Please confirm the material category manually."}
    arr = (np.asarray(img, dtype=np.float32) / 255.0 - [0.485, 0.456, 0.406]) / [0.229, 0.224, 0.225]
    arr = arr.transpose(2, 0, 1)[None].astype(np.float32)
    logits = _session.run(None, {_session.get_inputs()[0].name: arr})[0][0]
    p = np.exp(logits - logits.max())
    p /= p.sum()
    top = np.argsort(p)[::-1][:3]
    raw = _labels[int(top[0])]
    cat = MVP_MAP.get(raw.lower())
    conf = float(p[top[0]])
    needs = cat is None or conf < config.VISION_CONFIDENCE_MIN
    msg = ("Unsupported or prohibited category for EcoLoop MVP. Please confirm manually." if cat is None
           else ("Low confidence. Please confirm." if needs else "Predicted by ONNX waste classifier (AI-estimated)."))
    return {"available": True, "raw_label": raw, "category": cat, "confidence": round(conf, 3), "needs_confirmation": needs,
            "top3": [{"label": _labels[int(i)], "p": round(float(p[i]), 3)} for i in top], "message": msg}
