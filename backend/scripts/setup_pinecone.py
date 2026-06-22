"""
Setup script: Initialize Pinecone index.
Run once: python -m scripts.setup_pinecone
"""
import sys
sys.path.insert(0, ".")

from app.core.vectorstore.pinecone_client import PineconeService


def main():
    print("Initializing Pinecone index...")
    pinecone = PineconeService()
    pinecone.ensure_index_exists()
    stats = pinecone.get_stats()
    print(f"Index ready. Stats: {stats}")


if __name__ == "__main__":
    main()
