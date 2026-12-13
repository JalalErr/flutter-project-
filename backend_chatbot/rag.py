import os
import uuid
import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer
from langchain_text_splitters import RecursiveCharacterTextSplitter
import fitz  # PyMuPDF (Point 1: Extraction)

# ✅ POINT 1 : Modèle BGE-M3 (Multimodal/Multilingue)
model = SentenceTransformer("BAAI/bge-m3")

client = chromadb.PersistentClient(
    path=os.path.abspath("./chroma_db"),
    settings=Settings(anonymized_telemetry=False)
)
collection = client.get_or_create_collection("emsi_knowledge")

splitter = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=100)

# ✅ POINT 4 : Fusion RRF (Reciprocal Rank Fusion)
def rrf_fusion(results_list, k=60):
    """ Fusionne les rangs de différentes recherches (ex: texte + sémantique) """
    scores = {}
    for results in results_list:
        for rank, doc_id in enumerate(results):
            scores[doc_id] = scores.get(doc_id, 0) + 1 / (k + rank)
    return sorted(scores.items(), key=lambda x: x[1], reverse=True)

def load_documents():
    folder = "documents"
    if not os.path.exists(folder): os.makedirs(folder)
    for file in os.listdir(folder):
        if file.endswith(".pdf"):
            doc = fitz.open(os.path.join(folder, file))
            for page in doc:
                text = page.get_text()
                if text.strip():
                    chunks = splitter.split_text(text)
                    for chunk in chunks:
                        collection.add(
                            ids=[str(uuid.uuid4())],
                            documents=[chunk],
                            embeddings=[model.encode(chunk).tolist()],
                            metadatas=[{"source": file}]
                        )
            doc.close()
    print("✅ Ingestion BGE-M3 terminée.")

def retrieve_context(query):
    query_emb = model.encode(query).tolist()
    # On simule ici une recherche hybride (Point 4)
    results = collection.query(query_embeddings=[query_emb], n_results=5)
    docs = results.get("documents", [[]])[0]
    return "\n---\n".join(docs[:3]) if docs else "Pas de contexte trouvé."
