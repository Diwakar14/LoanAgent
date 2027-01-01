from dotenv import load_dotenv
load_dotenv()

from ingestor import ingest_policy_document, DocType
import database
import embedder

def main() -> None:
    """Read and chunk the Markdown loan guidelines."""

    with database.get_connection() as conn:
        document_id = 4  # Replace with the actual document ID you want to search for
        query_embedding = embedder.get_embeddings("can i take loan against bank security?")  # Replace with the actual embedding vector you want to search with
        top_k = 5  # Number of similar chunks to retrieve

        results = database.search_similar(
            conn,
            query_embedding,
            limit=top_k,
            document_id=document_id,
        )

        print(f"Top {top_k} similar chunks for document ID {document_id}:")
        if not results:
            print("No chunks found for this active document.")
        for result in results:
            print(result)

    # ingest_policy_document(
    #     document_path="./data/01_loan_verification_guidelines.md",
    #     title="Loan Guidelines",
    #     policy_version="1.0",
    #     status="active",
    #     doc_type=DocType.MD,
    # )

if __name__ == "__main__":
    main()
