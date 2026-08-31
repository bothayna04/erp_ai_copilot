import ollama

def generate_llm_response(user_message: str) -> str:
    response = ollama.chat(
        model='llama3:8b', 
        messages=[
            {'role': 'system', 'content': 'Tu es l\'ERP AI Copilot, expert Sage X3.'},
            {'role': 'user', 'content': user_message}
        ],
        # 👇 AJOUT : On force la taille du contexte à son maximum (8192 tokens)
        options={
            'num_ctx': 2048
        }
    )
    return response['message']['content']