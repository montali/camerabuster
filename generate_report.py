import os
import json
import glob
import re # Import regex for Markdown block parsing

OUTPUT_DIR = "output"
REPORT_FILENAME = "deputy_analysis_report.md"

def parse_json_file(file_path):
    """
    Parses a JSON file, handling cases where the JSON might be embedded in a Markdown block.
    Extracts 'score' and 'explanation'.
    Assumes the JSON has top-level 'score' (int/float) and 'explanation' (str) keys.
    """
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()

            # Attempt direct JSON parsing first
            try:
                data = json.loads(content)
            except json.JSONDecodeError:
                # If direct parsing fails, look for a Markdown JSON block
                json_match = re.search(r"```json\n(.*?)\n```", content, re.DOTALL)
                if json_match:
                    json_str = json_match.group(1)
                    data = json.loads(json_str)
                else:
                    print(f"Warning: No valid JSON found (direct or in Markdown block) in {file_path}. Skipping.")
                    return None
            
            score = data.get('score')
            explanation = data.get('explanation')
            
            # Basic validation
            if not isinstance(score, (int, float)):
                print(f"Warning: Score in {file_path} is not a number. Skipping.")
                return None
            if not isinstance(explanation, str):
                print(f"Warning: Explanation in {file_path} is not a string. Skipping.")
                return None
                
            return {'score': score, 'explanation': explanation}
    except json.JSONDecodeError as e:
        print(f"Error decoding JSON from {file_path}: {e}")
        return None
    except Exception as e:
        print(f"Error reading or parsing {file_path}: {e}")
        return None

def generate_report():
    all_deputy_data = []
    
    json_files = glob.glob(os.path.join(OUTPUT_DIR, "**", "*_analysis.json"), recursive=True)
    
    all_files = json_files

    if not all_files:
        print(f"No JSON analysis files or raw text files found in '{OUTPUT_DIR}'. Please run process_deputies.py first.")
        return

    print(f"Found {len(all_files)} analysis files to process.")

    for file_path in all_files:
        # Extract deputy name from the parent directory name.
        # Example: output/ALIFANO Enrica/ALIFANO Enrica_analysis.json
        # The deputy name is the directory name "ALIFANO Enrica".
        deputy_name = os.path.basename(os.path.dirname(file_path))


        parsed_data = parse_json_file(file_path)
        if parsed_data:
            all_deputy_data.append({
                'deputy_name': deputy_name,
                'score': parsed_data['score'],
                'explanation': parsed_data['explanation']
            })

    # Sort by score in descending order
    all_deputy_data.sort(key=lambda x: x['score'], reverse=True)

    # Generate Markdown table
    markdown_content = "# Deputy Analysis Report\n\n"
    markdown_content += "| Deputy Name | Score | Explanation |\n"
    markdown_content += "|-------------|-------|-------------|\n"

    for data in all_deputy_data:
        # Sanitize explanation for Markdown table: replace newlines and pipes
        explanation_sanitized = data['explanation'].replace('\n', ' ').replace('|', '\\|')
        markdown_content += f"| {data['deputy_name']} | {data['score']} | {explanation_sanitized} |\n"

    # Write to Markdown file in the root directory
    report_path = os.path.join(".", REPORT_FILENAME)
    try:
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(markdown_content)
        print(f"\nReport successfully generated at: {report_path}")
    except Exception as e:
        print(f"Error writing report to {report_path}: {e}")

if __name__ == "__main__":
    generate_report()