import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin, urlparse
import json
import time
import os

BASE_URL = "https://eldenringnightreign.wiki.fextralife.com"
START_URL = "https://eldenringnightreign.wiki.fextralife.com/Elden+Ring+Nightreign+Wiki"
OUTPUT_FILE = "wiki_data.json"
VISITED_FILE = "visited_urls.json"
DELAY = 1.5  # secondes entre chaque requête

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
}

# Préfixes à ignorer (pages inutiles pour le RAG)
SKIP_PREFIXES = [
    "/Special:", "/User:", "/Talk:", "/File:", "/Template:",
    "/Category:", "/Help:", "/?", "/index.php"
]


def load_json(path, default):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def is_valid_url(url):
    parsed = urlparse(url)
    if parsed.netloc and parsed.netloc != urlparse(BASE_URL).netloc:
        return False
    path = parsed.path
    for prefix in SKIP_PREFIXES:
        if path.startswith(prefix):
            return False
    if "#" in url:
        return False
    return True


def extract_content(soup, url):
    # Titre de la page
    title = ""
    h1 = soup.find("h1")
    if h1:
        title = h1.get_text(strip=True)

    # Contenu principal — Fextralife utilise #wiki-content ou .wiki-content
    content_div = (
        soup.find(id="wiki-content-block")
        or soup.find(class_="wiki-content-block")
        or soup.find(id="content")
        or soup.find("article")
    )

    if not content_div:
        return None

    # Supprimer les éléments parasites
    for tag in content_div.find_all(["script", "style", "nav", "footer",
                                      "aside", "table.ratingtable",
                                      "div.comments-area", "div.social-buttons"]):
        tag.decompose()

    # Extraire le texte propre par bloc (titres + paragraphes)
    chunks = []
    current_section = title
    buffer = []

    for tag in content_div.find_all(["h1", "h2", "h3", "h4", "p", "li", "td", "th"]):
        text = tag.get_text(" ", strip=True)
        if not text:
            continue

        if tag.name in ["h1", "h2", "h3", "h4"]:
            if buffer:
                chunks.append({
                    "section": current_section,
                    "text": " ".join(buffer)
                })
                buffer = []
            current_section = text
        else:
            buffer.append(text)

    if buffer:
        chunks.append({
            "section": current_section,
            "text": " ".join(buffer)
        })

    return {"url": url, "title": title, "chunks": chunks}


def extract_links(soup, current_url):
    links = set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        full_url = urljoin(current_url, href)
        # Normaliser : retirer fragment et query
        parsed = urlparse(full_url)
        clean = parsed._replace(fragment="", query="").geturl()
        if is_valid_url(clean):
            links.add(clean)
    return links


def scrape():
    visited = set(load_json(VISITED_FILE, []))
    all_data = load_json(OUTPUT_FILE, [])
    queue = [START_URL] if START_URL not in visited else []

    print(f"Démarrage — {len(visited)} pages déjà visitées, {len(all_data)} pages sauvegardées")

    while queue:
        url = queue.pop(0)

        if url in visited:
            continue

        print(f"  Scraping : {url}")
        visited.add(url)

        try:
            response = requests.get(url, headers=HEADERS, timeout=15)
            if response.status_code != 200:
                print(f"    -> Erreur HTTP {response.status_code}, on passe")
                continue
        except Exception as e:
            print(f"    -> Erreur réseau : {e}")
            continue

        soup = BeautifulSoup(response.text, "lxml")

        # Extraire contenu
        page_data = extract_content(soup, url)
        if page_data and page_data["chunks"]:
            all_data.append(page_data)
            print(f"    -> '{page_data['title']}' — {len(page_data['chunks'])} sections")
        else:
            print(f"    -> Pas de contenu utile")

        # Découvrir nouveaux liens
        new_links = extract_links(soup, url)
        for link in new_links:
            if link not in visited and link not in queue:
                queue.append(link)

        # Sauvegarder régulièrement
        if len(visited) % 10 == 0:
            save_json(OUTPUT_FILE, all_data)
            save_json(VISITED_FILE, list(visited))
            print(f"  [Checkpoint] {len(all_data)} pages sauvegardées, {len(queue)} dans la queue")

        time.sleep(DELAY)

    # Sauvegarde finale
    save_json(OUTPUT_FILE, all_data)
    save_json(VISITED_FILE, list(visited))
    print(f"\nTerminé ! {len(all_data)} pages collectées → {OUTPUT_FILE}")


if __name__ == "__main__":
    scrape()
