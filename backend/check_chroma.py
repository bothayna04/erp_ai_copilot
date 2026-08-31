from app.infrastructure.rag.vector_store import ChromaVectorStore

print("1. Création du Vector Store...")
store = ChromaVectorStore()

print("2. Vector Store créé")

print(f"Collection : {store.collection_name}")
print(f"Dossier ChromaDB : {store.persist_dir}")

print("3. Lecture du nombre de chunks...")
count = store.count()
print(f"Nombre de chunks : {count}")

print("4. Lecture des sources...")
sources = store.get_sources()

print(f"Nombre de sources : {len(sources)}")

for source in sources:
    print(f" - {source}")

print("5. Vérification terminée")