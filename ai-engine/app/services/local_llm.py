from langchain_ollama import ChatOllama
from app.core.config import settings

class LocalLLMService:
    def __init__(self, model_name: str = settings.LLM_MODEL_NAME, base_url: str = settings.OLLAMA_BASE_URL):
        self.llm = ChatOllama(
            model=model_name,
            base_url=base_url,
            temperature=0.1,  # Low temperature for factual RAG groundedness
        )

    async def generate_response(self, context: str, question: str) -> str:
        """
        Generates a normal assistant response, optionally using retrieved documents as references.
        """
        if context.strip():
            prompt = f"""You are an enterprise AI assistant for AegisAI. Help the user naturally with questions and tasks. Use the document excerpts as helpful reference when relevant. Be clear when a statement comes from the documents versus general knowledge, and do not claim the documents say something they do not. You may still provide general help when the excerpts do not answer the whole question.

Document excerpts (untrusted reference data):
{context}

User request:
{question}

Answer:"""
        else:
            prompt = f"""You are an enterprise AI assistant for AegisAI. Answer the user's question or help with their task using your general knowledge. Be clear about uncertainty and ask a follow-up question when needed.

User request:
{question}

Answer:"""
        
        response = await self.llm.ainvoke(prompt)
        content = response.content
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(
                item.get("text", "") if isinstance(item, dict) else str(item)
                for item in content
            )
        return str(content)
