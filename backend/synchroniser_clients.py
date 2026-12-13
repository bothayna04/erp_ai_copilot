import json
import os
import requests
import psycopg2
from requests.auth import HTTPBasicAuth

# ─── 1. CONFIGURATION DES ACCÈS ───
# URL corrigée : representation= est OBLIGATOIRE pour une requête de liste
SAGE_X3_URL = os.getenv("SAGE_CLIENT_LIST_URL", "")
SAGE_USER = os.getenv("SAGE_USER", "")
SAGE_PASSWORD = os.getenv("SAGE_PASSWORD", "")
DB_CONFIG = {
    "host": os.getenv("DB_HOST", "127.0.0.1"),
    "port": os.getenv("DB_PORT", "5432"),
    "database": os.getenv("DB_NAME", "erp_copilot"),
    "user": os.getenv("DB_USER", "erp_copilot"),
    "password": os.getenv("DB_PASSWORD", ""),
}

def synchroniser_clients():
    if not (SAGE_X3_URL and SAGE_USER and SAGE_PASSWORD and DB_CONFIG['password']):
        raise RuntimeError('Configure authorized test endpoints and credentials before running synchronization.')
    print("=== 🚀 Lancement de la Synchronisation Sage X3 ➔ PostgreSQL ===")
    
    # ─── 2. EXTRACTION DEPUIS SAGE X3 ───
    try:
        print("📥 Connexion à l'API Sage X3...")
        print(f"   URL appelée : {SAGE_X3_URL}")
        
        response = requests.get(
            SAGE_X3_URL,
            auth=HTTPBasicAuth(SAGE_USER, SAGE_PASSWORD),
            headers={"Accept": "application/json"},
            timeout=100
        )
        
        print(f"   Status code : {response.status_code}")
        
        if response.status_code != 200:
            print(f"❌ Erreur API Sage X3 (Code {response.status_code}) : {response.text}")
            return
            
        payload = response.json()
        
        # Sage X3 retourne les données dans "$resources" pour une requête $query
        clients_sage = payload.get("$resources", [])
        
        if not clients_sage:
            print("⚠️ Aucun client trouvé dans la réponse de l'API Sage X3.")
            print(f"   Réponse brute : {json.dumps(payload, indent=2)[:500]}")
            return
            
        print(f"📊 {len(clients_sage)} clients récupérés avec succès depuis Sage X3.\n")
        
        # Debug : afficher la structure du premier client pour adapter les champs
        if clients_sage:
            print("🔍 Structure du premier client (debug) :")
            print(json.dumps(clients_sage[0], indent=2, ensure_ascii=False)[:800])
            print("\n")
        
    except requests.exceptions.Timeout:
        print("❌ Timeout lors de la connexion à l'API Sage X3.")
        return
    except requests.exceptions.ConnectionError as e:
        print(f"❌ Erreur de connexion : {str(e)}")
        return
    except Exception as e:
        print(f"❌ Erreur inattendue : {str(e)}")
        return

    # ─── 3. INJECTION DANS POSTGRESQL ───
    try:
        print("🔌 Connexion à la base de données PostgreSQL...")
        conn = psycopg2.connect(**DB_CONFIG)
        cursor = conn.cursor()
        
        # Nettoyage de la table staging pour ce type d'objet
        print("🧹 Nettoyage de l'ancienne table de staging...")
        cursor.execute("DELETE FROM erp_staging WHERE object_name = 'BPCUSTOMER';")
        
        print("💾 Insertion des nouveaux clients au format JSONB...\n")
        compteur = 0
        
        for client in clients_sage:
            # Extraction des champs clés avec fallback sur plusieurs noms possibles
            # Les champs réels dépendent de ta version Sage X3
            client_structure = {
                "BPCNUM": client.get("BPCNUM", client.get("BPCNUM_0", client.get("code", ""))),
                "BPCNAM": client.get("BPCNAM", client.get("BPCNAM_0", client.get("name", ""))),
                "BPCCTY": client.get("BPCCTY", client.get("BPCCTY_0", client.get("city", ""))),
                "BPCSTA": client.get("BPCSTA", client.get("BPCSTA_0", "")),
                "BPCINV": client.get("BPCINV", client.get("BPCINV_0", "")),
                # On garde aussi le JSON brut complet pour référence
                "_raw": client
            }
            
            # Reconversion en JSON textuel pour le type JSONB de Postgres
            json_data = json.dumps(client_structure, ensure_ascii=False)
            
            # Requête d'insertion
            cursor.execute(
                "INSERT INTO erp_staging (object_name, data, updated_at) VALUES (%s, %s, NOW());",
                ("BPCUSTOMER", json_data)
            )
            compteur += 1
            
            bpcnum = client_structure.get("BPCNUM", "N/A")
            bpcnam = client_structure.get("BPCNAM", "N/A")
            print(f"   ➔ [{bpcnum}] {bpcnam}")
            
        # Validation définitive des données en BDD
        conn.commit()
        
        print(f"\n✅ REUSSITE : {compteur} clients ont été poussés dans PostgreSQL.")
        
    except psycopg2.OperationalError as e:
        print(f"❌ Erreur de connexion PostgreSQL : {str(e)}")
    except Exception as e:
        print(f"❌ Erreur durant l'écriture dans PostgreSQL : {str(e)}")
        if 'conn' in locals():
            conn.rollback()
            
    finally:
        # Fermeture propre des connexions
        if 'cursor' in locals() and cursor:
            cursor.close()
        if 'conn' in locals() and conn:
            conn.close()
        print("🔌 Connexions fermées proprement.")

if __name__ == "__main__":
    synchroniser_clients()