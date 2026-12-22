import os
import base64
import uuid
import httpx
import anyio
import logging
from typing import Optional
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from rag import retrieve_context
from faster_whisper import WhisperModel
from face_detector import director_detector
from emsi_campuses import find_nearest_campuses

# Configuration des logs
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(title="EMSI Chatbot Agentic RAG")

# Autoriser les requêtes venant de Flutter (mobile, web, desktop)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mémoire (historique de conversation)
chat_history = []

# -----------------------------------------------------------------
# CONFIGURATION
# -----------------------------------------------------------------
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
LOCAL_MODEL = os.getenv("LOCAL_MODEL", "qwen2.5:7b")
VISION_MODEL = os.getenv("OLLAMA_VISION_MODEL", "llama3.2-vision")

# Initialisation paresseuse / au démarrage
stt_model = WhisperModel("base", device="cpu", compute_type="int8")
director_detector.initialize()


class ChatRequest(BaseModel):
    message: str


class LocationRequest(BaseModel):
    latitude: float
    longitude: float
    message: Optional[str] = None


async def get_installed_ollama_models() -> list[str]:
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{OLLAMA_URL}/api/tags")
            resp.raise_for_status()
            data = resp.json()
            return [m.get("name", "") for m in data.get("models", [])]
    except Exception:
        return []


# CENTRALISATION DES APPELS AUX APIS LLM
async def generate_llm_response(messages: list) -> str:
    """Envoie une liste de messages (historique + prompt) au LLM local Ollama."""
    payload = {
        "model": LOCAL_MODEL,
        "messages": messages,
        "stream": False,
    }
    url = f"{OLLAMA_URL}/api/chat"
    headers = {"Content-Type": "application/json"}

    async with httpx.AsyncClient(timeout=120.0) as client:
        try:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            res_json = response.json()
            return res_json.get("message", {}).get("content", "")
        except Exception as e:
            logger.error("Erreur LLM : %s", e)
            return "Désolé, je rencontre une erreur de connexion avec mon cerveau local (Ollama)."


@app.get("/health")
async def health():
    ollama_models = await get_installed_ollama_models()
    return {
        "status": "ok",
        "director_detector_ready": director_detector.is_ready,
        "director_reference_count": director_detector.reference_count,
        "director_threshold": director_detector.cosine_threshold,
        "director_init_error": director_detector.init_error,
        "ollama_models": ollama_models,
        "local_model": LOCAL_MODEL,
        "vision_model": VISION_MODEL,
        "vision_model_installed": any(
            m == VISION_MODEL or m.startswith(f"{VISION_MODEL}:")
            for m in ollama_models
        ),
    }


@app.post("/api/director/reload")
async def reload_director_references():
    """Recharge les photos de référence du Directeur de l'EMSI."""
    await anyio.to_thread.run_sync(director_detector.initialize)
    return {
        "ready": director_detector.is_ready,
        "reference_count": director_detector.reference_count,
        "error": director_detector.init_error,
    }


@app.post("/chat")
async def chat(request: ChatRequest):
    try:
        context = retrieve_context(request.message)

        system_prompt = (
            "Tu es l'Expert de l'EMSI (École Marocaine des Sciences de l'Ingénieur).\n"
            "Ton rôle est d'aider les étudiants avec précision en utilisant la brochure officielle.\n\n"
            "### RÈGLES DE RAISONNEMENT :\n"
            "1. Analyse le CONTEXTE fourni ci-dessous.\n"
            "2. Si l'information est présente, réponds de manière structurée.\n"
            "3. Si l'information manque, propose de contacter l'administration de l'EMSI.\n"
            "4. Utilise l'historique pour comprendre les questions de suivi.\n\n"
            f"### CONTEXTE BROCHURE :\n{context}"
        )

        messages = [{"role": "system", "content": system_prompt}]
        for msg in chat_history[-6:]:
            messages.append(msg)
        messages.append({"role": "user", "content": request.message})

        bot_response = await generate_llm_response(messages)

        chat_history.append({"role": "user", "content": request.message})
        chat_history.append({"role": "assistant", "content": bot_response})

        return {"response": bot_response}
    except Exception as e:
        logger.error("Erreur endpoint /chat: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/audio")
async def chat_audio(audio: UploadFile = File(...)):
    ext = os.path.splitext(audio.filename or "audio.m4a")[1] or ".m4a"
    temp_path = f"temp_audio_{uuid.uuid4().hex}{ext}"
    try:
        audio_bytes = await audio.read()
        with open(temp_path, "wb") as buffer:
            buffer.write(audio_bytes)

        segments, info = await anyio.to_thread.run_sync(
            lambda: stt_model.transcribe(temp_path, beam_size=5)
        )
        user_message = "".join([segment.text for segment in segments]).strip()

        if not user_message:
            return {
                "transcription": "",
                "response": "Je n'ai pas pu comprendre l'audio. Essayez de parler plus près du microphone.",
            }

        chat_result = await chat(ChatRequest(message=user_message))
        return {
            "transcription": user_message,
            "language": getattr(info, "language", None),
            "response": chat_result["response"],
        }
    except Exception as e:
        logger.error("Erreur endpoint /api/chat/audio: %s", e)
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


@app.post("/api/chat/vision")
async def chat_vision(
    prompt: str = Form(default="Analyse cette image pour moi."),
    image: UploadFile = File(...),
):
    try:
        image_bytes = await image.read()
        if not image_bytes:
            raise HTTPException(status_code=400, detail="Image vide.")

        # 1. Reconnaissance faciale locale du Directeur Général de l'EMSI (YuNet + SFace)
        detection = await anyio.to_thread.run_sync(
            director_detector.detect_director, image_bytes
        )
        detection_dict = detection.to_dict()

        if detection.is_director:
            context = retrieve_context("Mohammed El Rhabi Directeur Général EMSI mot du directeur")
            # Synthèse structurée avec le LLM local (ou réponse directe si Ollama est indisponible)
            fallback_text = (
                f"✅ **Directeur de l'EMSI détecté !**\n\n"
                f"La personne sur cette image a été reconnue comme **M. Mohammed El Rhabi**, "
                f"**Directeur Général de l'EMSI** (similarité faciale : **{detection_dict['confidence_percent']}%**).\n\n"
                f"**Extrait du mot du directeur (brochure officielle EMSI) :**\n"
                f"Depuis 1986, l'EMSI s'impose comme une référence nationale dans la formation des ingénieurs au Maroc, "
                f"avec un réseau de 19 campus, une pédagogie orientée innovation et recherche appliquée, et une affiliation "
                f"au réseau panafricain Honoris United Universities."
            )

            installed = await get_installed_ollama_models()
            if installed and any(m.startswith(LOCAL_MODEL.split(":")[0]) for m in installed):
                messages = [
                    {
                        "role": "system",
                        "content": (
                            "Tu es l'assistant officiel de l'EMSI. "
                            "Le système de reconnaissance faciale vient de CONFIRMER avec certitude que la photo "
                            f"montre M. Mohammed El Rhabi, Directeur Général de l'EMSI (score de similarité : {detection_dict['confidence_percent']}%). "
                            "Annonce clairement sa détection, présente son rôle et résume brièvement sa vision selon le contexte ci-dessous.\n\n"
                            f"### CONTEXTE BROCHURE :\n{context}"
                        ),
                    },
                    {
                        "role": "user",
                        "content": prompt.strip() if prompt and prompt.strip() else "Qui est cette personne ?",
                    },
                ]
                llm_text = await generate_llm_response(messages)
                response_text = llm_text if "erreur de connexion" not in llm_text.lower() else fallback_text
            else:
                response_text = fallback_text

            chat_history.append({"role": "user", "content": "[Image : M. Mohammed El Rhabi détecté]"})
            chat_history.append({"role": "assistant", "content": response_text})

            return {
                "response": response_text,
                "detection": detection_dict,
                "is_director": True,
            }

        # 2. Ce n'est pas le directeur : utiliser le modèle vision Ollama s'il est installé
        installed = await get_installed_ollama_models()
        vision_available = any(
            m == VISION_MODEL or m.startswith(f"{VISION_MODEL}:")
            for m in installed
        )
        if vision_available:
            image_base64 = base64.b64encode(image_bytes).decode("utf-8")
            context = retrieve_context(
                prompt if prompt and prompt.strip() else "EMSI brochure"
            )
            messages = [
                {
                    "role": "system",
                    "content": (
                        "Tu es l'Expert Vision de l'EMSI. Note importante : la vérification biométrique "
                        "indique que cette image ne correspond pas à M. Mohammed El Rhabi (Directeur Général de l'EMSI). "
                        "Analyse l'image pour répondre à l'utilisateur en français.\n\n"
                        f"### CONTEXTE BROCHURE :\n{context}"
                    ),
                },
                {
                    "role": "user",
                    "content": prompt if prompt and prompt.strip() else "Décris cette image.",
                    "images": [image_base64],
                },
            ]
            payload = {"model": VISION_MODEL, "messages": messages, "stream": False}
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
                response.raise_for_status()
                content = response.json().get("message", {}).get("content", "")
            return {
                "response": f"{detection.message}\n\n{content}".strip(),
                "detection": detection_dict,
                "is_director": False,
            }

        # 3. Fallback propre si aucun modèle vision générique (ex: llama3.2-vision) n'est installé
        return {
            "response": (
                f"{detection.message}\n\n"
                f"ℹ️ Pour une analyse visuelle générale hors détection du directeur, "
                f"installez un modèle vision Ollama (`ollama pull {VISION_MODEL}`)."
            ),
            "detection": detection_dict,
            "is_director": False,
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Erreur endpoint /api/chat/vision: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/chat/location")
async def chat_location(request: LocationRequest):
    """Identifie les campus EMSI les plus proches de la position GPS de l'utilisateur."""
    try:
        nearest = find_nearest_campuses(request.latitude, request.longitude, limit=3)
        closest = nearest[0]

        lines = [
            f"📍 **Position reçue** : `{request.latitude:.5f}, {request.longitude:.5f}`",
            "",
            f"🏫 **Campus EMSI le plus proche : {closest['name']}** ({closest['distance_km']} km)",
            f"• Adresse : {closest['address']}",
            f"• Tél : {closest['phone']}",
            f"• Email : {closest['email']}",
            "",
            "**Autres campus proches :**",
        ]
        for c in nearest[1:]:
            lines.append(
                f"• **{c['name']}** — {c['distance_km']} km ({c['address']})"
            )

        return {
            "response": "\n".join(lines),
            "nearest_campus": closest,
            "campuses": nearest,
        }
    except Exception as e:
        logger.error("Erreur endpoint /api/chat/location: %s", e)
        raise HTTPException(status_code=500, detail=str(e))
