import asyncio
import io
import logging
import time
import urllib.parse
from dataclasses import dataclass
from typing import List, Dict, Optional, Callable, Awaitable, Set

import bs4
from bs4 import BeautifulSoup
import httpx
import pdfplumber
from playwright.async_api import async_playwright, TimeoutError as PlaywrightTimeoutError

from app.config import settings

logger = logging.getLogger(__name__)

# Extensions to skip for web crawling (never scrape these as HTML pages)
SKIP_EXTENSIONS: Set[str] = {
    ".jpg", ".jpeg", ".png", ".gif", ".svg", ".css", ".js", ".ico",
    ".woff", ".woff2", ".mp4", ".mp3", ".avi", ".zip", ".tar", ".gz"
}

# Standard browser User-Agent for all scraping requests
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)

# Standard HTTP headers
DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept-Language": "en-US,en;q=0.9",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
}


@dataclass
class ScrapedPage:
    url: str
    html: str                    # full raw HTML
    text_content: str            # visible text only (no tags)
    title: str
    meta_description: str
    headings: List[str]          # all h1–h3 text values
    internal_links: List[str]    # same-domain hrefs found on this page
    pdf_links: List[str]         # absolute URLs to .pdf files found
    image_urls: List[str]        # absolute URLs to all img src values
    cad_file_links: List[str]    # .dwg .sldprt .step .iges .stl .dxf .obj links
    status_code: int
    render_method: str           # "static" or "playwright"
    scrape_time_seconds: float


@dataclass
class ScrapedSite:
    root_url: str
    domain: str
    pages: List[ScrapedPage]
    pdf_texts: Dict[str, str]    # pdf_url → extracted text
    total_scrape_time: float
    error: Optional[str]         # None if successful


async def detect_render_method(url: str, client: httpx.AsyncClient) -> str:
    """
    Fetch with httpx. If response body has less than 400 chars of
    visible text (after stripping tags), return "playwright".
    Otherwise return "static".
    Use a real browser User-Agent header for all requests.
    """
    try:
        logger.info(f"Detecting render method for: {url}")
        # Perform standard GET request
        response = await client.get(url, headers=DEFAULT_HEADERS, timeout=settings.REQUEST_TIMEOUT)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, "lxml")
        
        # Strip script and style tags to calculate clean visible text
        for tag in soup(["script", "style"]):
            tag.decompose()
            
        visible_text = soup.get_text(separator=" ")
        # Strip excessive spaces
        visible_text_clean = " ".join(visible_text.split())
        
        char_count = len(visible_text_clean)
        logger.info(f"Page character count for {url}: {char_count}")
        
        if char_count < 400:
            logger.info(f"Render method for {url} detected as: playwright (less than 400 chars: {char_count})")
            return "playwright"
        else:
            logger.info(f"Render method for {url} detected as: static ({char_count} chars)")
            return "static"
            
    except Exception as e:
        logger.warning(f"Error during render method detection for {url}: {e}. Defaulting to static.")
        return "static"


def _parse_html_content(
    url: str, 
    html_content: str, 
    status_code: int, 
    render_method: str, 
    elapsed_time: float
) -> ScrapedPage:
    """
    Shared helper to parse HTML using BeautifulSoup and return a structured ScrapedPage object.
    """
    soup = BeautifulSoup(html_content, "lxml")
    
    # 1. Page Title
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()
        
    # 2. Meta Description
    meta_description = ""
    meta_tag = soup.find("meta", attrs={"name": "description"}) or soup.find("meta", attrs={"property": "og:description"})
    if meta_tag and meta_tag.get("content"):
        meta_description = str(meta_tag.get("content")).strip()

    # 3. Headings (h1, h2, h3)
    headings = []
    for tag in ["h1", "h2", "h3"]:
        for h in soup.find_all(tag):
            txt = h.get_text().strip()
            if txt:
                headings.append(txt)

    # 4. Text Content (remove scripts, style tags)
    soup_text = BeautifulSoup(html_content, "lxml")
    for tag in soup_text(["script", "style", "noscript", "iframe"]):
        tag.decompose()
    text_content = " ".join(soup_text.get_text(separator=" ").split())

    # 5. Extract links and files
    parsed_url = urllib.parse.urlparse(url)
    domain = parsed_url.netloc

    internal_links: Set[str] = set()
    pdf_links: Set[str] = set()
    cad_links: Set[str] = set()
    image_urls: Set[str] = set()

    # Define CAD extensions
    cad_extensions = {
        ".dwg", ".sldprt", ".step", ".stp", ".iges", ".igs", 
        ".stl", ".dxf", ".obj", ".sldasm", ".slddrw"
    }

    # Extract all elements
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if not href or href.startswith(("#", "javascript:", "mailto:", "tel:")):
            continue
            
        # Resolve to absolute URL
        absolute_url = urllib.parse.urljoin(url, href)
        
        # Clean query parameters / fragments for extension checks
        clean_path = urllib.parse.urlparse(absolute_url).path.lower()
        
        # Skip standard media assets from main crawler queue
        has_skip_ext = any(clean_path.endswith(ext) for ext in SKIP_EXTENSIONS)
        if has_skip_ext:
            if clean_path.endswith(".pdf"):
                pdf_links.add(absolute_url)
            continue

        # Check for PDF
        if clean_path.endswith(".pdf"):
            pdf_links.add(absolute_url)
            
        # Check for CAD files
        elif any(clean_path.endswith(ext) for ext in cad_extensions):
            cad_links.add(absolute_url)
            
        # Check for internal link
        else:
            resolved_parsed = urllib.parse.urlparse(absolute_url)
            if resolved_parsed.netloc == domain:
                # Standardize url (strip fragments, trailing slash)
                std_url = urllib.parse.urlunparse((
                    resolved_parsed.scheme,
                    resolved_parsed.netloc,
                    resolved_parsed.path.rstrip("/"),
                    resolved_parsed.params,
                    resolved_parsed.query,
                    ""
                ))
                internal_links.add(std_url)

    # Extract image links
    for img in soup.find_all("img", src=True):
        src = img["src"].strip()
        if src:
            abs_img_url = urllib.parse.urljoin(url, src)
            image_urls.add(abs_img_url)

    return ScrapedPage(
        url=url,
        html=html_content,
        text_content=text_content,
        title=title,
        meta_description=meta_description,
        headings=headings,
        internal_links=list(internal_links),
        pdf_links=list(pdf_links),
        image_urls=list(image_urls),
        cad_file_links=list(cad_links),
        status_code=status_code,
        render_method=render_method,
        scrape_time_seconds=elapsed_time
    )


async def fetch_static(url: str, client: httpx.AsyncClient) -> ScrapedPage:
    """
    Use httpx async GET to fetch the static HTML of a web page.
    Uses headers mimicking a real browser and parses it via BeautifulSoup lxml.
    """
    start_time = time.monotonic()
    try:
        logger.info(f"Fetching static page: {url}")
        response = await client.get(url, headers=DEFAULT_HEADERS, timeout=settings.REQUEST_TIMEOUT)
        response.raise_for_status()
        
        elapsed = time.monotonic() - start_time
        return _parse_html_content(
            url=url,
            html_content=response.text,
            status_code=response.status_code,
            render_method="static",
            elapsed_time=elapsed
        )
        
    except httpx.TimeoutException as te:
        logger.error(f"Timeout while fetching static URL: {url} - {te}")
        elapsed = time.monotonic() - start_time
        return _create_error_scraped_page(url, 408, "static", elapsed)
    except httpx.HTTPStatusError as hse:
        logger.error(f"HTTP error {hse.response.status_code} on static URL: {url}")
        elapsed = time.monotonic() - start_time
        return _create_error_scraped_page(url, hse.response.status_code, "static", elapsed)
    except Exception as e:
        logger.exception(f"Unexpected error fetching static URL: {url}")
        elapsed = time.monotonic() - start_time
        return _create_error_scraped_page(url, 0, "static", elapsed)


async def fetch_playwright(url: str) -> ScrapedPage:
    """
    Use async_playwright context manager.
    Launches Chromium in headless mode. Set viewport 1280x800.
    Scrolls, handles lazy-loading, and returns fully parsed dynamic HTML.
    """
    start_time = time.monotonic()
    browser = None
    try:
        logger.info(f"Fetching dynamically with Playwright: {url}")
        async with async_playwright() as p:
            # Launch Chromium in headless mode
            browser = await p.chromium.launch(headless=True)
            
            # Create a context with browser headers
            context = await browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent=USER_AGENT
            )
            
            page = await context.new_page()
            
            # Go to URL with wait_until='networkidle' or standard timeout
            try:
                await page.goto(url, wait_until="networkidle", timeout=30000)
            except PlaywrightTimeoutError:
                # If networkidle times out, we continue with whatever loaded
                logger.warning(f"Playwright navigation timed out on networkidle for {url}. Attempting processing anyway.")

            # Wait for DOM readyState complete
            await page.wait_for_function("document.readyState === 'complete'")
            
            # Initial scroll to bottom
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(2.0)  # Wait for lazy loaded resources
            
            # Secondary scroll to capture infinite scroll structures
            await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
            await asyncio.sleep(1.0)
            
            # Retrieve DOM content
            html_content = await page.content()
            
            # Fetch status code (defaulting to 200 since we reached it)
            status_code = 200
            
            elapsed = time.monotonic() - start_time
            
            # Parse DOM
            scraped_page = _parse_html_content(
                url=url,
                html_content=html_content,
                status_code=status_code,
                render_method="playwright",
                elapsed_time=elapsed
            )
            
            # Close browser context
            await context.close()
            await browser.close()
            return scraped_page

    except PlaywrightTimeoutError as te:
        logger.error(f"Playwright Timeout on URL: {url} - {te}")
        elapsed = time.monotonic() - start_time
        return _create_error_scraped_page(url, 408, "playwright", elapsed)
    except Exception as e:
        logger.exception(f"Playwright execution error on URL: {url}")
        elapsed = time.monotonic() - start_time
        return _create_error_scraped_page(url, 0, "playwright", elapsed)
    finally:
        # Guarantee browser cleanup
        if browser:
            try:
                await browser.close()
            except Exception:
                pass


def _create_error_scraped_page(url: str, status_code: int, render_method: str, elapsed: float) -> ScrapedPage:
    """
    Constructs an empty ScrapedPage object representing a scraping failure.
    """
    return ScrapedPage(
        url=url,
        html="",
        text_content="",
        title="",
        meta_description="",
        headings=[],
        internal_links=[],
        pdf_links=[],
        image_urls=[],
        cad_file_links=[],
        status_code=status_code,
        render_method=render_method,
        scrape_time_seconds=elapsed
    )


def prioritise_links(links: List[str], domain: str) -> List[str]:
    """
    Sort internal links so the most signal-rich pages are scraped first.
    Priority scoring criteria (highest score first):
    - TIER 1 (score 100): careers, jobs, vacancies, hiring, recruitment
    - TIER 2 (score 80):  products, services, solutions, capabilities, portfolio
    - TIER 3 (score 70):  engineering, design, manufacturing, production, r&d, technical
    - TIER 4 (score 60):  about, company, profile, team, overview
    - TIER 5 (score 50):  downloads, resources, catalogue, brochure, datasheet
    - TIER 6 (score 30):  contact, location, reach-us
    - TIER 0 (score 0):   login, cart, checkout, privacy, terms, sitemap, blog (SKIP these)
    """
    scored_links = []
    
    # Clean and match lists
    t1 = ["careers", "jobs", "vacancies", "hiring", "recruitment"]
    t2 = ["products", "services", "solutions", "capabilities", "portfolio"]
    t3 = ["engineering", "design", "manufacturing", "production", "r&d", "technical"]
    t4 = ["about", "company", "profile", "team", "overview"]
    t5 = ["downloads", "resources", "catalogue", "brochure", "datasheet"]
    t6 = ["contact", "location", "reach-us"]
    t0 = ["login", "cart", "checkout", "privacy", "terms", "sitemap", "blog"]

    # Filter out duplicate URLs and resolve domain constraints
    unique_links = list(set(links))

    for url in unique_links:
        parsed = urllib.parse.urlparse(url)
        path = parsed.path.lower()
        query = parsed.query.lower()
        combined_path = f"{path}/{query}"
        
        # Filter: Skip completely if the URL netloc does not match target domain
        if parsed.netloc != domain:
            continue
            
        # Match score by tiers
        if any(keyword in combined_path for keyword in t0):
            continue  # Skip Tier 0 links
        elif any(keyword in combined_path for keyword in t1):
            score = 100
        elif any(keyword in combined_path for keyword in t2):
            score = 80
        elif any(keyword in combined_path for keyword in t3):
            score = 70
        elif any(keyword in combined_path for keyword in t4):
            score = 60
        elif any(keyword in combined_path for keyword in t5):
            score = 50
        elif any(keyword in combined_path for keyword in t6):
            score = 30
        else:
            score = 10  # Standard low tier score for generic pages

        scored_links.append((url, score))

    # Sort descending by score, returning only the URL strings
    scored_links.sort(key=lambda item: item[1], reverse=True)
    return [url for url, _ in scored_links]


async def extract_pdf_text(pdf_url: str, client: httpx.AsyncClient) -> str:
    """
    Download PDF with httpx using stream. Aborts if file is larger than 10MB.
    Extracts text using pdfplumber up to MAX_PDF_PAGES.
    Returns empty string on any error.
    """
    try:
        logger.info(f"Downloading PDF: {pdf_url}")
        
        # Download PDF in chunks to inspect size
        async with client.stream("GET", pdf_url, headers=DEFAULT_HEADERS, timeout=settings.REQUEST_TIMEOUT) as response:
            if response.status_code >= 400:
                logger.error(f"Failed to fetch PDF {pdf_url}: status {response.status_code}")
                return ""
                
            # Read and verify content length header if present
            content_length = response.headers.get("content-length")
            if content_length and int(content_length) > 10 * 1024 * 1024:
                logger.warning(f"PDF {pdf_url} size exceeds 10MB limit. Skipping.")
                return ""

            # Standard chunk buffer stream read
            bytes_buffer = bytearray()
            total_bytes = 0
            async for chunk in response.iter_bytes():
                bytes_buffer.extend(chunk)
                total_bytes += len(chunk)
                if total_bytes > 10 * 1024 * 1024:
                    logger.warning(f"PDF {pdf_url} data stream exceeded 10MB. Aborting download.")
                    return ""

        # Extract text via pdfplumber
        logger.info(f"Extracting PDF text for: {pdf_url}")
        pdf_file = io.BytesIO(bytes_buffer)
        
        text_pages = []
        with pdfplumber.open(pdf_file) as pdf:
            # Read up to MAX_PDF_PAGES
            max_pages = min(len(pdf.pages), settings.MAX_PDF_PAGES)
            for i in range(max_pages):
                page_text = pdf.pages[i].extract_text()
                if page_text:
                    text_pages.append(page_text)
                    
        full_text = "\n".join(text_pages)
        # Strip excessive whitespace
        clean_text = "\n".join([line.strip() for line in full_text.splitlines() if line.strip()])
        return clean_text

    except Exception as e:
        logger.warning(f"Error extracting text from PDF {pdf_url}: {e}")
        return ""


async def scrape_site(
    url: str,
    max_pages: int,
    progress_callback: Callable[[int, str], Awaitable[None]]
) -> ScrapedSite:
    """
    Orchestrate full multi-page crawling and scraping of a given target site.
    Handles static vs. JS pages, priorities, concurrent scraping, and PDF downloads.
    """
    start_time = time.monotonic()
    
    # 1. Normalise URL
    parsed_root = urllib.parse.urlparse(url)
    if not parsed_root.scheme:
        # Standard default to https
        normalized_url = "https://" + url.lstrip("/")
        parsed_root = urllib.parse.urlparse(normalized_url)
    else:
        normalized_url = url
        
    root_clean = urllib.parse.urlunparse((
        parsed_root.scheme,
        parsed_root.netloc,
        parsed_root.path.rstrip("/"),
        parsed_root.params,
        parsed_root.query,
        ""
    ))

    domain = parsed_root.netloc
    logger.info(f"Orchestrating crawl on domain: {domain} (normalized start: {root_clean})")

    # Maintain states
    scraped_pages: Dict[str, ScrapedPage] = {}
    visited_urls: Set[str] = set()
    all_discovered_pdfs: Set[str] = set()
    
    # Create httpx AsyncClient
    client_limits = httpx.Limits(max_keepalive_connections=5, max_connections=10)
    async with httpx.AsyncClient(
        limits=client_limits,
        verify=False,
        follow_redirects=True,
        timeout=settings.REQUEST_TIMEOUT
    ) as client:
        
        # 4. Detect render method for homepage
        await progress_callback(5, "Detecting homepage rendering method...")
        render_method = await detect_render_method(root_clean, client)
        
        # 5. Scrape root URL
        await progress_callback(10, f"Scraping homepage ({render_method} mode)...")
        if render_method == "playwright":
            root_page = await fetch_playwright(root_clean)
        else:
            root_page = await fetch_static(root_clean, client)
            
        scraped_pages[root_clean] = root_page
        visited_urls.add(root_clean)
        
        # Collect initial links
        queue = prioritise_links(root_page.internal_links, domain)
        all_discovered_pdfs.update(root_page.pdf_links)

        # 7. Semaphore for concurrency limit
        sem = asyncio.Semaphore(settings.MAX_CONCURRENT_SCRAPERS)
        
        async def scrape_single_page(target_url: str):
            async with sem:
                # Double check visited
                if target_url in visited_urls:
                    return
                visited_urls.add(target_url)
                
                # Determine render method for subpages
                sub_render_method = await detect_render_method(target_url, client)
                
                # Fetch page content
                if sub_render_method == "playwright":
                    res = await fetch_playwright(target_url)
                else:
                    res = await fetch_static(target_url, client)
                    
                scraped_pages[target_url] = res
                all_discovered_pdfs.update(res.pdf_links)

        # Continue gathering up to max_pages
        active_tasks = []
        pages_to_scrape = max_pages - 1 # already scraped root
        
        logger.info(f"Initial link queue contains {len(queue)} priority URLs.")

        # Trigger concurrency run loop
        while queue and len(scraped_pages) < max_pages:
            next_batch = []
            while queue and len(scraped_pages) + len(next_batch) < max_pages:
                next_url = queue.pop(0)
                if next_url not in visited_urls:
                    next_batch.append(next_url)

            if not next_batch:
                break
                
            logger.info(f"Queueing next concurrent batch of size {len(next_batch)}")
            
            # Setup dynamic updates
            progress_pct = int(10 + (len(scraped_pages) / max_pages) * 50)
            await progress_callback(
                progress_pct, 
                f"Scraping pages: crawled {len(scraped_pages)}/{max_pages} sites..."
            )
            
            # Gather execution
            sub_tasks = [asyncio.create_task(scrape_single_page(u)) for u in next_batch]
            await asyncio.gather(*sub_tasks, return_exceptions=True)

            # Refeed priority queues with new internal links discovered
            combined_new_links = []
            for p_obj in scraped_pages.values():
                combined_new_links.extend(p_obj.internal_links)
            queue = prioritise_links(combined_new_links, domain)

        # 9. Extract PDF text
        pdf_texts: Dict[str, str] = {}
        dedup_pdfs = list(all_discovered_pdfs)[:5] # up to 5 PDFs concurrently
        
        if dedup_pdfs:
            logger.info(f"Found {len(all_discovered_pdfs)} PDFs total. Extracting text for up to 5...")
            await progress_callback(70, f"Extracting content from {len(dedup_pdfs)} PDF files found...")
            
            # Setup semaphore for PDF extraction limit
            pdf_sem = asyncio.Semaphore(5)
            
            async def run_pdf_extraction(pdf_url: str):
                async with pdf_sem:
                    text = await extract_pdf_text(pdf_url, client)
                    if text:
                        pdf_texts[pdf_url] = text

            pdf_tasks = [asyncio.create_task(run_pdf_extraction(u)) for u in dedup_pdfs]
            await asyncio.gather(*pdf_tasks, return_exceptions=True)

        await progress_callback(95, "Completing page scraper synchronization...")
        
        total_time = time.monotonic() - start_time
        
        # Build and return ScrapedSite
        return ScrapedSite(
            root_url=root_clean,
            domain=domain,
            pages=list(scraped_pages.values()),
            pdf_texts=pdf_texts,
            total_scrape_time=total_time,
            error=None
        )
