import llama_cpp
import os

model_path = os.environ.get("EMBEDDING_MODEL")
llm = llama_cpp.Llama(model_path=model_path, embedding=True, verbose=False)

def get_embeddings(text):
    embed_vector = llm.create_embedding(text)
    embedding = embed_vector["data"][0]["embedding"]
    return embedding
