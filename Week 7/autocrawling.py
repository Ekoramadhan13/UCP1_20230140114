# -*- coding: utf-8 -*-
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

import requests
from bs4 import BeautifulSoup
from pymongo import MongoClient, InsertOne
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin
from datetime import datetime
import re

# ==================== KONFIGURASI MONGODB ATLAS ====================
MONGO_URI = "mongodb+srv://ekoramadhan1113_db_user:JeHNGzZXAurIFJQv@project.jcn78yq.mongodb.net/"
DATABASE_NAME = "cnbc_news"
COLLECTION_NAME = "articles"

client = MongoClient(
    MONGO_URI,
    tlsAllowInvalidCertificates=True,
    serverSelectionTimeoutMS=30000
)
collection = client[DATABASE_NAME][COLLECTION_NAME]

try:
    client.admin.command('ping')
    print("[OK] Connected to MongoDB Atlas")
except Exception as e:
    print(f"[ERROR] MongoDB connection failed: {e}")
    exit()

# ==================== KONFIGURASI CRAWLING ====================
BASE_URL = "https://www.cnbcindonesia.com"

# Halaman tag ESG yang aktif (pagination: ?page=N)
SOURCE_PAGES = [
    "https://www.cnbcindonesia.com/tag/esg",
    "https://www.cnbcindonesia.com/tag/esg?page=2",
    "https://www.cnbcindonesia.com/tag/esg-sustainability-forum",
]

MAX_DOCUMENTS = 10

# Pola URL artikel CNBC Indonesia: /{channel}/{14digit}-{angka}-{angka}/{slug}
ARTICLE_PATTERN = re.compile(
    r'https://www\.cnbcindonesia\.com/'
    r'(news|research|market|tech|lifestyle|entrepreneur|syariah|mymoney|cuap-cuap-cuan)'
    r'/\d{14}-\d+-\d+/.+'
)

session = requests.Session()
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                  "AppleWebKit/537.36 (KHTML, like Gecko) "
                  "Chrome/120.0.0.0 Safari/537.36"
}

total_documents = 0


# ==================== FUNGSI EKSTRAK DETAIL ARTIKEL ====================
def get_article_detail(article_url, judul):
    try:
        resp = session.get(article_url, headers=headers, timeout=10)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, 'lxml')

        # Tanggal publish
        tanggal = None
        date_meta = soup.find('meta', {'property': 'article:published_time'})
        if date_meta and date_meta.get('content'):
            tanggal = date_meta['content']
        else:
            for sel in ['.date', '.time', 'span[class*="date"]', 'span[class*="time"]']:
                el = soup.select_one(sel)
                if el:
                    tanggal = el.get_text(strip=True)
                    break

        # Author
        author = None
        author_meta = soup.find('meta', {'name': 'author'})
        if author_meta and author_meta.get('content'):
            author = author_meta['content']
        else:
            for sel in ['.author', '.writer', 'span[class*="author"]', 'div[class*="author"]']:
                el = soup.select_one(sel)
                if el:
                    author = el.get_text(strip=True)
                    break

        # Tag / keywords
        tags = None
        keywords_meta = soup.find('meta', {'name': 'keywords'})
        if keywords_meta and keywords_meta.get('content'):
            tags = keywords_meta['content']
        else:
            breadcrumb = soup.select('.breadcrumb a, .topic a, a[class*="tag"]')
            if breadcrumb:
                tags = ', '.join([b.get_text(strip=True) for b in breadcrumb if b.get_text(strip=True)])

        # Isi berita
        isi_berita = ''
        for sel in ['.detail_text', '.article__content', '.content-body', 'article .text', 'article']:
            content_div = soup.select_one(sel)
            if content_div:
                paragraphs = content_div.find_all('p')
                isi_berita = ' '.join([p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)])
                if isi_berita:
                    break

        # Thumbnail
        thumbnail = None
        og_image = soup.find('meta', {'property': 'og:image'})
        if og_image and og_image.get('content'):
            thumbnail = og_image['content']
        else:
            for sel in ['.lead img', 'article img', 'figure img']:
                img_tag = soup.select_one(sel)
                if img_tag and img_tag.get('src'):
                    thumbnail = urljoin(BASE_URL, img_tag['src'])
                    break

        return {
            'url': article_url,
            'judul': judul,
            'tanggal_publish': tanggal,
            'author': author,
            'tag_kategori': tags,
            'isi_berita': isi_berita,
            'thumbnail': thumbnail,
            'scraped_at': datetime.now()
        }

    except Exception as e:
        print(f"  [ERROR] Gagal ekstrak {article_url}: {e}")
        return None


# ==================== FUNGSI AMBIL LINK ARTIKEL ====================
def get_article_links_from_page(page_url):
    links = []
    try:
        resp = session.get(page_url, headers=headers, timeout=10)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, 'lxml')

        seen = set()
        for a in soup.find_all('a', href=True):
            href = a['href']
            # Lengkapi URL relatif
            if href.startswith('/'):
                href = BASE_URL + href
            # Cocokkan pola URL artikel CNBC Indonesia
            if ARTICLE_PATTERN.match(href) and href not in seen:
                seen.add(href)
                # Cari judul dari heading terdekat
                judul = ''
                parent = a
                for _ in range(5):
                    h = parent.find(['h1', 'h2', 'h3', 'h4'])
                    if h:
                        judul = h.get_text(strip=True)
                        break
                    if parent.parent is None:
                        break
                    parent = parent.parent
                if not judul:
                    judul = a.get_text(strip=True) or 'No Title'
                links.append((href, judul[:150]))

        print(f"       -> {len(links)} artikel ditemukan")
        return links

    except Exception as e:
        print(f"[ERROR] Gagal mengambil {page_url}: {e}")
        return []


# ==================== FUNGSI UTAMA ====================
def crawl_cnbc_environmental():
    global total_documents
    print("=" * 60)
    print("Crawling CNBC Indonesia - Environmental Sustainability")
    print(f"Target: {MAX_DOCUMENTS} artikel | Sumber: {len(SOURCE_PAGES)} halaman")
    print("=" * 60)

    all_links = []

    for page_url in SOURCE_PAGES:
        if len(all_links) >= MAX_DOCUMENTS * 3:
            break
        print(f"\n[INFO] Scraping: {page_url}")
        links = get_article_links_from_page(page_url)
        all_links.extend(links)

    # Hapus duplikat URL
    unique_links = {}
    for url, jdl in all_links:
        if url not in unique_links:
            unique_links[url] = jdl
    all_links = list(unique_links.items())
    print(f"\n[INFO] Total link unik: {len(all_links)}")

    if not all_links:
        print("[WARNING] Tidak ada link artikel ditemukan.")
        return

    # Ambil detail artikel secara paralel
    results = []
    tasks = []
    with ThreadPoolExecutor(max_workers=5) as executor:
        for url, judul in all_links:
            if total_documents >= MAX_DOCUMENTS:
                break
            future = executor.submit(get_article_detail, url, judul)
            tasks.append(future)

        for future in as_completed(tasks):
            if total_documents >= MAX_DOCUMENTS:
                break
            detail = future.result()
            if detail:
                results.append(InsertOne(detail))
                total_documents += 1
                print(f"  [OK] ({total_documents}/{MAX_DOCUMENTS}) {detail['judul'][:70]}")

    # Simpan ke MongoDB
    if results:
        try:
            print(f"\n[INFO] Menyimpan {len(results)} dokumen ke MongoDB...")
            write_result = collection.bulk_write(results, ordered=False)
            print(f"[SUCCESS] Tersimpan {write_result.inserted_count} artikel")
        except Exception as e:
            print(f"[ERROR] Gagal menyimpan ke MongoDB: {e}")
    else:
        print("[WARNING] Tidak ada artikel berhasil diekstrak.")

    print(f"\n[SELESAI] Total artikel tersimpan: {total_documents}")


if __name__ == "__main__":
    crawl_cnbc_environmental()