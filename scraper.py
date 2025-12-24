import argparse
import logging
import os
import re
import json
import requests
import shutil
import time
from pathlib import Path
import multiprocessing

# Selenium imports
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service as ChromeService
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

# Basic logging configuration
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')

# --- Constants ---
BASE_URL = "https://www.camera.it"
DEPUTIES_LIST_URL = f"{BASE_URL}/leg19/28"
# Final directory for organized PDFs
FINAL_OUTPUT_DIR = Path("./output")

def setup_driver() -> webdriver.Chrome:
    """Sets up the Selenium Chrome WebDriver."""
    logging.info("Setting up Chrome WebDriver...")
    options = webdriver.ChromeOptions()
    options.add_argument("--headless")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    
    service = ChromeService(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    logging.info("WebDriver setup complete.")
    return driver

def sanitize_filename(name: str) -> str:
    """Removes or replaces characters that are invalid for file/dir names."""
    return "".join(c for c in name if c.isalnum() or c in (' ', '_')).rstrip()

def download_file(deputy_name: str, year: str, pdf_url: str):
    """Downloads a file from a URL and saves it."""
    logging.info(f"Downloading document for {deputy_name} - {year} from {pdf_url}...")
    
    try:
        response = requests.get(pdf_url, stream=True)
        response.raise_for_status()

        # Create final destination directory
        deputy_dir = FINAL_OUTPUT_DIR / deputy_name
        deputy_dir.mkdir(exist_ok=True)
        
        # Save file
        destination_path = deputy_dir / f"{year}.pdf"
        with open(destination_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        logging.info(f"Successfully saved: {destination_path}")

    except Exception as e:
        logging.error(f"Failed to download file for {year}: {e}", exc_info=True)

def process_deputy(driver: webdriver.Chrome, deputy_url: str):
    """Processes a single deputy's page to find and download PDFs."""
    logging.info(f"Processing deputy: {deputy_url}")
    driver.get(deputy_url)
    wait = WebDriverWait(driver, 10)

    try:
        # Extract and sanitize deputy name
        name_element = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "div.nominativo")))
        full_name = name_element.text.split('-')[0].strip()
        deputy_name = sanitize_filename(full_name)
        logging.info(f"Found deputy: {deputy_name}")

        # Get page source and find the JSON data
        page_source = driver.page_source
        json_match = re.search(r"const text = '({.*?})';", page_source)

        if not json_match:
            logging.warning(f"No JSON data found for {deputy_name}.")
            return

        json_data = json.loads(json_match.group(1))
        
        if 'documenti' not in json_data or not json_data['documenti']:
            logging.warning(f"No documents found in JSON for {deputy_name}.")
            return

        logging.info(f"Found {len(json_data['documenti'])} document(s) for {deputy_name}.")

        for doc in json_data['documenti']:
            year = str(doc.get('anno'))
            pdf_url = doc.get('url')
            if not year or not pdf_url:
                logging.warning(f"Missing year or URL in doc for {deputy_name}: {doc}")
                continue
            
            download_file(deputy_name, year, pdf_url)

    except Exception as e:
        logging.error(f"Failed to process deputy {deputy_url}: {e}", exc_info=True)

def worker(letter_href: str):
    """Worker function to process all deputies for a given letter."""
    logging.info(f"Worker started for letter: {letter_href}")
    driver = setup_driver()
    try:
        driver.get(letter_href)
        wait = WebDriverWait(driver, 10)
        time.sleep(2) # Give some time for the content to load

        # Wait for the deputy list container to be present after filtering
        list_container = wait.until(
            EC.presence_of_element_located((By.CSS_SELECTOR, "div.list_wrapper ul.list_wrapper_ul"))
        )
        
        # Extract deputy links for the current letter
        deputy_elements = list_container.find_elements(By.CSS_SELECTOR, "li.list_wrapper div.vcard div.fn a")
        deputy_links = [elem.get_attribute('href') for elem in deputy_elements]
        logging.info(f"Found {len(deputy_links)} deputies for this letter.")
        
        for link in deputy_links:
            process_deputy(driver, link)
            time.sleep(1) # Small delay between processing deputies

    except Exception as e:
        logging.error(f"Error in worker for letter {letter_href}: {e}", exc_info=True)
    finally:
        driver.quit()
        logging.info(f"Worker finished for letter: {letter_href}")


def main():
    """Main function to run the scraper."""
    parser = argparse.ArgumentParser(description="Scrape PDFs from camera.it.")
    # The --limit argument is removed as it's not straightforward to implement with this parallel model.
    # We will process all letters in parallel.
    args = parser.parse_args()

    logging.info("Starting scraper...")
    
    # Create necessary directories
    FINAL_OUTPUT_DIR.mkdir(exist_ok=True)

    # Use a single driver instance to get the initial letter links
    driver = setup_driver()
    letter_hrefs = []
    try:
        driver.get(DEPUTIES_LIST_URL)
        wait = WebDriverWait(driver, 10)

        # Handle cookie consent
        try:
            cookie_button = wait.until(
                EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Accetta')]"))
            )
            cookie_button.click()
            logging.info("Clicked cookie consent button.")
        except Exception:
            logging.info("Cookie consent button not found or not clickable.")
        
        # Find all letter links
        initial_letter_links = wait.until(
            EC.presence_of_all_elements_located((By.CSS_SELECTOR, "div.letteredeputati ul li a"))
        )
        letter_hrefs = [link.get_attribute('href') for link in initial_letter_links]
    finally:
        driver.quit()

    if not letter_hrefs:
        logging.error("Could not retrieve letter links. Exiting.")
        return

    # Use a multiprocessing pool to process letters in parallel
    # By default, Pool() uses cpu_count() number of processes.
    with multiprocessing.Pool() as pool:
        pool.map(worker, letter_hrefs)

    logging.info("Scraper finished.")


if __name__ == "__main__":
    # This is important for multiprocessing on some platforms (like Windows)
    multiprocessing.freeze_support()
    main()