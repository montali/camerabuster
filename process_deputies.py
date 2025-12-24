import os
import json
import requests
import base64
import glob
from concurrent.futures import ThreadPoolExecutor, as_completed # Added for concurrency

# --- Configuration ---
SYSTEM_PROMPT = """
This directory contains dichiarazioni patrimoniali for a member of italian Camera Dei Deputati. You need to analyze the PDFs and report back - in the form of a JSON - findings regarding corruption. We're looking for signals like "owning a company that could get public money", "working on laws that might advantage something they own", "owning property in weird locations". After that, you need to give a score from 1 to 5 on how bad the signals from this politician are. The output JSON will contain a `score` field and an `explanation` field. 1 is no corruption for sure, 5 is very strong signalsof corruption. Feel free to use the websearch tool to investigate the properties, like companies or terrains/houses, to understand more about them. Also look for ties with the deputees' families and close friends.
Only output the json, no markdown blocks.
"""
OPENROUTER_API_BASE = "https://openrouter.ai/api/v1"
OPENROUTER_MODEL = "google/gemini-3-flash-preview"
PDF_PROCESSING_ENGINE = "mistral-ocr" 
OUTPUT_DIR = "output"
API_KEY = os.getenv("OPENROUTERKEY")
MAX_CONCURRENT_DEPUTIES = 5 # New: Maximum number of deputies to process concurrently

# --- Utility Functions ---
def encode_pdf_to_base64(pdf_path):
    """
    Reads a PDF file and returns its base64 encoded string as a data URL.
    """
    try:
        with open(pdf_path, "rb") as pdf_file:
            encoded_string = base64.b64encode(pdf_file.read()).decode('utf-8')
            return f"data:application/pdf;base64,{encoded_string}"
    except Exception as e:
        print(f"Error encoding PDF {pdf_path}: {e}")
        return None

def call_openrouter_api(messages, deputy_name):
    """
    Calls the OpenRouter API with the given messages and PDF attachments.
    """
    if not API_KEY:
        raise ValueError("OPENROUTERKEY environment variable not set.")

    headers = {
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
    }
    
    payload = {
        "model": OPENROUTER_MODEL,
        "messages": messages,
        "plugins": [
            {
                "id": "file-parser",
                "pdf": {
                    "engine": PDF_PROCESSING_ENGINE
                }
            }
        ]
    }
    
    try:
        response = requests.post(f"{OPENROUTER_API_BASE}/chat/completions", headers=headers, json=payload)
        response.raise_for_status()
        return response.json()
    except requests.exceptions.RequestException as e:
        print(f"OpenRouter API call for {deputy_name} failed: {e}")
        if hasattr(e, 'response') and e.response is not None:
            print(f"Response status code: {e.response.status_code}")
            print(f"Response content: {e.response.text}")
        return None

def process_single_deputy(deputy_name):
    """
    Processes a single deputy's directory: finds PDFs, calls API, saves response.
    This function will be run concurrently.
    """
    deputy_path = os.path.join(OUTPUT_DIR, deputy_name)
    print(f"\n[START] Processing deputy: {deputy_name}")

    pdf_files = glob.glob(os.path.join(deputy_path, "*.pdf"))
    if not pdf_files:
        print(f"[SKIP] No PDF files found for {deputy_name}.")
        return

    user_message_content = [
        {"type": "text", "text": f"Analyze the following documents for {deputy_name}:"}
    ]
    
    for pdf_file in pdf_files:
        # print(f"  Encoding PDF: {os.path.basename(pdf_file)}") # Too verbose for concurrent logs
        base64_pdf_data = encode_pdf_to_base64(pdf_file)
        if base64_pdf_data:
            user_message_content.append({
                "type": "file",
                "file": {
                    "filename": os.path.basename(pdf_file),
                    "file_data": base64_pdf_data
                }
            })
        else:
            print(f"  [ERROR] Skipping {os.path.basename(pdf_file)} for {deputy_name} due to encoding error.")

    if len(user_message_content) == 1:
        print(f"[SKIP] No valid PDFs encoded for {deputy_name}. Skipping API call.")
        return

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_message_content}
    ]

    print(f"  [CALLING API] for {deputy_name}...")
    api_response = call_openrouter_api(messages, deputy_name)

    if api_response:
        if 'choices' in api_response and api_response['choices']:
            response_content = api_response['choices'][0]['message']['content']
            try:
                parsed_json = json.loads(response_content)
                output_filename = os.path.join(deputy_path, f"corruption_analysis.json")
                with open(output_filename, 'w', encoding='utf-8') as f:
                    json.dump(parsed_json, f, ensure_ascii=False, indent=2)
                print(f"[SUCCESS] Saved API response for {deputy_name} to {output_filename}")
            except json.JSONDecodeError:
                print(f"  [WARNING] API response for {deputy_name} was not valid JSON. Saving as raw text.")
                output_filename = os.path.join(deputy_path, f"corruption_analysis.json")
                with open(output_filename, 'w', encoding='utf-8') as f:
                    f.write(response_content)
                print(f"[SUCCESS] Saved raw API response for {deputy_name} to {output_filename}")
        else:
            print(f"  [ERROR] API response for {deputy_name} did not contain expected 'choices'.")
            if 'error' in api_response:
                print(f"  API Error details: {api_response['error']}")
    else:
        print(f"[FAIL] Failed to get API response for {deputy_name}. Check logs for details.")
    
    print(f"[END] Finished processing deputy: {deputy_name}")


# --- Main Logic ---
def process_deputies():
    if not os.path.exists(OUTPUT_DIR):
        print(f"Error: Output directory '{OUTPUT_DIR}' not found.")
        return

    deputy_dirs = [d for d in os.listdir(OUTPUT_DIR) if os.path.isdir(os.path.join(OUTPUT_DIR, d)) and not os.path.exists(os.path.join(OUTPUT_DIR, d, "corruption_analysis.json"))]
    
    if not deputy_dirs:
        print(f"No deputy directories found in '{OUTPUT_DIR}'.")
        return

    print(f"Found {len(deputy_dirs)} deputy directories to process.")
    print(f"Processing up to {MAX_CONCURRENT_DEPUTIES} deputies concurrently.")

    # Using ThreadPoolExecutor for I/O-bound tasks
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENT_DEPUTIES) as executor:
        # Submit tasks to the executor
        future_to_deputy = {executor.submit(process_single_deputy, deputy_name): deputy_name for deputy_name in sorted(deputy_dirs)}
        
        for future in as_completed(future_to_deputy):
            deputy_name = future_to_deputy[future]
            try:
                future.result() # This will re-raise any exceptions caught during execution
            except Exception as exc:
                print(f"[CRITICAL ERROR] Deputy {deputy_name} generated an exception: {exc}")

if __name__ == "__main__":
    process_deputies()
