from dotenv import load_dotenv
from fastapi import FastAPI

from narsa_chatbot.api.schemas import ChatRequest, ChatResponse
from rag import service as rag_service

load_dotenv(".env")

app = FastAPI(title="NARSA Intelligent Chatbot API", version="0.1.0")


@app.get("/health")
def health():
    return {"status": "ok", "service": "narsa-chatbot"}


@app.post("/chat", response_model=ChatResponse)
def chat(request: ChatRequest):
    result = rag_service.answer(request.message)
    return ChatResponse(
        answer=result.answer,
        status="ok",
        language=request.language,
        sources=result.sources,
        confident=result.confident,
    )
