import os
import base64
import httpx
import anyio
import logging
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from rag import retrieve_context
from faster_whisper import WhisperModel

# Configuration des logs
logging.basicConfig(level=logging.INFO)

app = FastAPI(title="EMSI Chatbot Agentic RAG")

# ✅ INDISPENSABLE : Autoriser les requêtes venant de Flutter
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ✅ POINT 5 : MÉMOIRE (Historique de conversation)
# Pour une démo, on utilise une liste globale. En production, on utiliserait un ID session.
chat_history = []

# -----------------------------------------------------------------
# ⚙️ CONFIGURATION
# -----------------------------------------------------------------
USE_OPENROUTER = False
OLLAMA_URL = "http://localhost:11434"
LOCAL_MODEL = "qwen2.5:7b"

# Initialisation de Whisper
stt_model = WhisperModel("base", device="cpu", compute_type="int8")

class ChatRequest(BaseModel):
    message: str

# 🎛️ CENTRALISATION DES APPELS AUX APIS LLM
async def generate_llm_response(messages: list):
    """ Envoie une liste de messages (historique + prompt) au LLM """
    payload = {
        "model": LOCAL_MODEL,
        "messages": messages,
        "stream": False
    }

    url = f"{OLLAMA_URL}/api/chat"
    headers = {"Content-Type": "application/json"}

    async with httpx.AsyncClient(timeout=None) as client:
        try:
            response = await client.post(url, json=payload, headers=headers)
            response.raise_for_status()
            res_json = response.json()
            return res_json.get("message", {}).get("content", "")
        except Exception as e:
            logging.error(f"Erreur LLM : {str(e)}")
            return "Désolé, je rencontre une erreur de connexion avec mon cerveau local (Ollama)."

@app.post("/chat")
async def chat(request: ChatRequest):
    try:
        # 1. RÉCUPÉRATION DU CONTEXTE (Point 1 & 4 via RAG.py)
        # BGE-M3 est utilisé en interne dans rag.py
        context = retrieve_context(request.message)

        # 2. SYSTÈME DE RAISONNEMENT (Point 5 : Expert EMSI)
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

        # 3. GESTION DE LA MÉMOIRE (On assemble l'historique)
        messages = [{"role": "system", "content": system_prompt}]
        # On ajoute les 6 derniers messages de l'historique pour garder le fil
        for msg in chat_history[-6:]:
            messages.append(msg)

        messages.append({"role": "user", "content": request.message})

        # 4. GÉNÉRATION DE LA RÉPONSE
        bot_response = await generate_llm_response(messages)

        # 5. MISE À JOUR DE LA MÉMOIRE
        chat_history.append({"role": "user", "content": request.message})
        chat_history.append({"role": "assistant", "content": bot_response})

        return {"response": bot_response}
    except Exception as e:
        logging.error(f"Erreur endpoint /chat: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/chat/audio")
async def chat_audio(audio: UploadFile = File(...)):
    try:
        temp_path = f"temp_{audio.filename}"
        with open(temp_path, "wb") as buffer:
            buffer.write(await audio.read())

        segments, _ = await anyio.to_thread.run_sync(
            lambda: stt_model.transcribe(temp_path, beam_size=5)
        )
        user_message = "".join([segment.text for segment in segments])
        os.remove(temp_path)

        return await chat(ChatRequest(message=user_message))
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/chat/vision")
async def chat_vision(prompt: str = Form(...), image: UploadFile = File(...)):
    try:
        image_bytes = await image.read()
        image_base64 = base64.b64encode(image_bytes).decode('utf-8')
        context = retrieve_context(prompt)

        # Pour la vision, on utilise un System Prompt adapté
        messages = [
            {"role": "system", "content": f"Tu es l'Expert Vision de l'EMSI. Contexte : {context}"},
            {
                "role": "user",
                "content": prompt,
                "images": [image_base64]
            }
        ]

        # Note : requiert 'llama3.2-vision' installé sur Ollama
        payload = {"model": "llama3.2-vision", "messages": messages, "stream": False}
        async with httpx.AsyncClient(timeout=None) as client:
            response = await client.post(f"{OLLAMA_URL}/api/chat", json=payload)
            return {"response": response.json()['message']['content']}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
