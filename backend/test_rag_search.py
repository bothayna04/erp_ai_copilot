from app.infrastructure.rag.embedding import OllamaEmbeddingProvider
from app.infrastructure.rag.vector_store import ChromaVectorStore


def main():
    question = "Comment gérer la comptabilité des tiers dans Sage X3 ?"

    print(f"\nQuestion : {question}\n")

    # 1. Génération de l'embedding de la question
    embedder = OllamaEmbeddingProvider()
    query_embedding = embedder.embed([question])[0]

    print(
        f"Embedding généré : {len(query_embedding)} dimensions"
    )

    # 2. Connexion à ChromaDB
    store = ChromaVectorStore()

    # 3. Recherche des chunks les plus proches
    results = store.collection.query(
        query_embeddings=[query_embedding],
        n_results=5,
        include=[
            "documents",
            "metadatas",
            "distances",
        ],
    )

    # 4. Affichage
    documents = results["documents"][0]
    metadatas = results["metadatas"][0]
    distances = results["distances"][0]

    print("\n===== RÉSULTATS RAG =====\n")

    for index, (document, metadata, distance) in enumerate(
        zip(documents, metadatas, distances),
        start=1,
    ):
        print(f"Résultat {index}")
        print(f"Source : {metadata.get('source')}")
        print(f"Distance : {distance:.4f}")
        print("Contenu :")
        print(document[:700])
        print("\n" + "=" * 70 + "\n")


if __name__ == "__main__":
    main()