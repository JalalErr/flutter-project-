import io
import logging
import os
from dataclasses import dataclass
from typing import List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_YUNET_PATH = os.path.join(BASE_DIR, "models", "face_detection_yunet_2023mar.onnx")
DEFAULT_SFACE_PATH = os.path.join(BASE_DIR, "models", "face_recognition_sface_2021dec.onnx")
DEFAULT_REF_DIR = os.path.join(BASE_DIR, "reference_images", "directeur_emsi")

SUPPORTED_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp", ".bmp")

# Seuil standard recommandé par OpenCV SFace pour la similarité cosinus.
DEFAULT_COSINE_THRESHOLD = float(os.getenv("DIRECTOR_FACE_THRESHOLD", "0.363"))
DIRECTOR_NAME = "Mohammed El Rhabi"
DIRECTOR_TITLE = "Directeur Général de l'EMSI"


@dataclass
class DetectionResult:
    is_director: bool
    faces_detected: int
    confidence: float
    threshold: float
    name: Optional[str]
    title: Optional[str]
    message: str
    reference_count: int
    matched_reference: Optional[str] = None
    best_face_box: Optional[List[int]] = None

    def to_dict(self) -> dict:
        return {
            "is_director": self.is_director,
            "faces_detected": self.faces_detected,
            "confidence": round(self.confidence, 4),
            "confidence_percent": round(max(0.0, min(1.0, self.confidence)) * 100, 1),
            "threshold": self.threshold,
            "name": self.name,
            "title": self.title,
            "message": self.message,
            "reference_count": self.reference_count,
            "matched_reference": self.matched_reference,
            "best_face_box": self.best_face_box,
        }


def _load_bgr_image(image_bytes: bytes, max_dim: int = 1280) -> np.ndarray:
    """Charge une image en BGR en respectant l'orientation EXIF (photos caméra mobile)."""
    with Image.open(io.BytesIO(image_bytes)) as img:
        img = ImageOps.exif_transpose(img)
        img = img.convert("RGB")
        if max(img.size) > max_dim:
            img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        rgb = np.array(img)
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)


class DirectorFaceDetector:
    """Détecte et reconnaît M. Mohammed El Rhabi (Directeur Général de l'EMSI) via YuNet + SFace."""

    def __init__(
        self,
        yunet_path: str = DEFAULT_YUNET_PATH,
        sface_path: str = DEFAULT_SFACE_PATH,
        ref_dir: str = DEFAULT_REF_DIR,
        cosine_threshold: float = DEFAULT_COSINE_THRESHOLD,
    ):
        self.yunet_path = yunet_path
        self.sface_path = sface_path
        self.ref_dir = ref_dir
        self.cosine_threshold = cosine_threshold

        self._detector = None
        self._recognizer = None
        self._reference_features: List[Tuple[str, np.ndarray]] = []
        self._initialized = False
        self._init_error: Optional[str] = None

    @property
    def is_ready(self) -> bool:
        return self._initialized and self._init_error is None and len(self._reference_features) > 0

    @property
    def reference_count(self) -> int:
        return len(self._reference_features)

    @property
    def init_error(self) -> Optional[str]:
        return self._init_error

    def initialize(self) -> None:
        """Initialise les modèles ONNX et calcule les empreintes faciales de référence."""
        self._reference_features = []
        self._init_error = None

        if not os.path.exists(self.yunet_path):
            self._init_error = f"Modèle YuNet introuvable : {self.yunet_path}"
            logger.error(self._init_error)
            return
        if not os.path.exists(self.sface_path):
            self._init_error = f"Modèle SFace introuvable : {self.sface_path}"
            logger.error(self._init_error)
            return

        try:
            self._detector = cv2.FaceDetectorYN.create(
                model=self.yunet_path,
                config="",
                input_size=(320, 320),
                score_threshold=0.7,
                nms_threshold=0.3,
                top_k=5000,
            )
            self._recognizer = cv2.FaceRecognizerSF.create(
                model=self.sface_path,
                config="",
            )
            self._load_references()
            self._initialized = True
            logger.info(
                "DirectorFaceDetector prêt (%d photo(s) de référence chargée(s), seuil=%.3f).",
                len(self._reference_features),
                self.cosine_threshold,
            )
        except Exception as exc:
            self._init_error = str(exc)
            logger.exception("Échec d'initialisation de DirectorFaceDetector : %s", exc)

    def ensure_ready(self) -> None:
        if not self._initialized:
            self.initialize()

    def _detect_faces(self, bgr_img: np.ndarray) -> np.ndarray:
        h, w = bgr_img.shape[:2]
        self._detector.setInputSize((w, h))
        _, faces = self._detector.detect(bgr_img)
        if faces is None:
            return np.empty((0, 15), dtype=np.float32)
        return faces

    def _extract_feature(self, bgr_img: np.ndarray, face: np.ndarray) -> np.ndarray:
        aligned = self._recognizer.alignCrop(bgr_img, face)
        return self._recognizer.feature(aligned)

    def _load_references(self) -> None:
        if not os.path.isdir(self.ref_dir):
            self._init_error = f"Dossier de référence introuvable : {self.ref_dir}"
            logger.warning(self._init_error)
            return

        for fname in sorted(os.listdir(self.ref_dir)):
            if not fname.lower().endswith(SUPPORTED_EXTENSIONS):
                continue
            path = os.path.join(self.ref_dir, fname)
            try:
                with open(path, "rb") as f:
                    bgr = _load_bgr_image(f.read())
                faces = self._detect_faces(bgr)
                if len(faces) == 0:
                    logger.warning("Aucun visage détecté dans la référence %s", fname)
                    continue
                # Prend le visage le plus grand sur la photo de référence.
                best_face = max(faces, key=lambda fc: float(fc[2]) * float(fc[3]))
                feat = self._extract_feature(bgr, best_face)
                self._reference_features.append((fname, feat))
                logger.info("Référence faciale chargée : %s", fname)
            except Exception as exc:
                logger.warning("Impossible de charger la référence %s : %s", fname, exc)

        if not self._reference_features:
            self._init_error = (
                f"Aucune photo de référence valide trouvée dans {self.ref_dir}."
            )

    def detect_director(self, image_bytes: bytes) -> DetectionResult:
        """Analyse une image et détermine si elle contient le Directeur Général de l'EMSI."""
        self.ensure_ready()

        if not self.is_ready:
            return DetectionResult(
                is_director=False,
                faces_detected=0,
                confidence=0.0,
                threshold=self.cosine_threshold,
                name=None,
                title=None,
                message=self._init_error or "Détecteur facial non prêt.",
                reference_count=self.reference_count,
            )

        try:
            bgr_img = _load_bgr_image(image_bytes)
        except Exception as exc:
            return DetectionResult(
                is_director=False,
                faces_detected=0,
                confidence=0.0,
                threshold=self.cosine_threshold,
                name=None,
                title=None,
                message=f"Image invalide ou illisible : {exc}",
                reference_count=self.reference_count,
            )

        faces = self._detect_faces(bgr_img)
        if len(faces) == 0:
            return DetectionResult(
                is_director=False,
                faces_detected=0,
                confidence=0.0,
                threshold=self.cosine_threshold,
                name=None,
                title=None,
                message="Aucun visage détecté dans l'image fournie.",
                reference_count=self.reference_count,
            )

        best_score = -1.0
        best_ref: Optional[str] = None
        best_box: Optional[List[int]] = None

        for face in faces:
            feat = self._extract_feature(bgr_img, face)
            for ref_name, ref_feat in self._reference_features:
                score = float(
                    self._recognizer.match(
                        ref_feat, feat, cv2.FaceRecognizerSF_FR_COSINE
                    )
                )
                if score > best_score:
                    best_score = score
                    best_ref = ref_name
                    x, y, w, h = [int(v) for v in face[:4]]
                    best_box = [x, y, w, h]

        is_match = best_score >= self.cosine_threshold
        pct = round(max(0.0, min(1.0, best_score)) * 100, 1)

        if is_match:
            return DetectionResult(
                is_director=True,
                faces_detected=len(faces),
                confidence=best_score,
                threshold=self.cosine_threshold,
                name=DIRECTOR_NAME,
                title=DIRECTOR_TITLE,
                message=(
                    f"Directeur de l'EMSI détecté : M. {DIRECTOR_NAME} "
                    f"({DIRECTOR_TITLE}) avec une similarité faciale de {pct}%."
                ),
                reference_count=self.reference_count,
                matched_reference=best_ref,
                best_face_box=best_box,
            )

        return DetectionResult(
            is_director=False,
            faces_detected=len(faces),
            confidence=max(0.0, best_score),
            threshold=self.cosine_threshold,
            name=None,
            title=None,
            message=(
                f"{len(faces)} visage(s) détecté(s), mais aucun ne correspond à "
                f"M. {DIRECTOR_NAME} ({DIRECTOR_TITLE}). "
                f"Score maximal : {pct}% (seuil : {round(self.cosine_threshold * 100, 1)}%)."
            ),
            reference_count=self.reference_count,
            matched_reference=best_ref,
            best_face_box=best_box,
        )


# Instance globale partagée par FastAPI.
director_detector = DirectorFaceDetector()
