import os
import truststore
truststore.inject_into_ssl()

from openai import OpenAI
from dotenv import load_dotenv

load_dotenv()

client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

print("Testing chat model (gpt-4o)...")
try:
    response = client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-4o"),
        max_tokens=20,
        messages=[{"role": "user", "content": "Reply with just: OK"}],
    )
    print(f"  Chat: {response.choices[0].message.content.strip()}")
except Exception as e:
    print(f"  Chat FAILED: {e}")

print("Testing embedding model (text-embedding-3-small)...")
try:
    response = client.embeddings.create(
        model="text-embedding-3-small",
        input="test",
    )
    print(f"  Embeddings: vector length = {len(response.data[0].embedding)}")
except Exception as e:
    print(f"  Embeddings FAILED: {e}")
