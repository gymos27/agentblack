import os
import sys
from dotenv import load_dotenv

# Ensure we can import modules from the current directory
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from llm.key_manager import get_key_manager

def test_model(model_name: str, keys: list):
    from google.genai import Client
    
    print(f"=== Testing Model: {model_name} ===")
    
    success = False
    for i, key in enumerate(keys):
        key_display = f"...{key[-4:]}" if len(key) >= 4 else "key"
        print(f"Trying key {i+1}/{len(keys)} (ending in {key_display})...")
        try:
            client = Client(api_key=key)
            response = client.models.generate_content(
                model=model_name,
                contents="Hi"
            )
            print(f"[SUCCESS] Key {i+1} worked!")
            print("Response:")
            print(response.text)
            success = True
            break
        except Exception as e:
            print(f"[FAILED] Key {i+1}: {e}\n")
            
    if not success:
        print(f"[ERROR] All {len(keys)} keys failed for {model_name}.\n")

def main():
    load_dotenv()
    
    # Models requested: Gemini 3.5 and 3.0
    gemini_3_5 = "models/gemini-3.5-flash"
    gemini_3_0 = "models/gemini-3-flash-preview"
    
    km = get_key_manager()
    all_keys = km.get_all_keys()
    
    print(f"Loaded {len(all_keys)} keys from KeyManager.\n")
    
    # Query Gemini 3.5
    test_model(gemini_3_5, all_keys)
    
    print("\n" + "="*50 + "\n")
    
    # Query Gemini 3.0
    test_model(gemini_3_0, all_keys)

if __name__ == "__main__":
    main()
