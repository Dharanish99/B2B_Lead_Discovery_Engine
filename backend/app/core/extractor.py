import json
import logging
import os
import re
import urllib.parse
from dataclasses import dataclass, asdict
from typing import List, Dict, Tuple, Optional, Set, Any

from bs4 import BeautifulSoup
from app.core.scraper import ScrapedSite, ScrapedPage

logger = logging.getLogger(__name__)

# --- SOLIDWORKS SIGNAL DICTIONARIES ---

DIRECT_SIGNALS = {
    "solidworks": 10, "solid works": 10, "solidworks premium": 10,
    "solidworks professional": 10, "dassault systèmes": 8, "dassault systemes": 8,
    "3dexperience": 7,
}

CAD_TOOL_SIGNALS = {
    "autocad": 7, "catia": 7, "creo": 7, "ptc creo": 7,
    "nx cad": 7, "siemens nx": 7, "fusion 360": 7, "autodesk inventor": 7,
    "solidedge": 7, "solid edge": 7, "rhino3d": 6, "rhinoceros": 6,
    "freecad": 5, "openscad": 5, "cad/cam": 6, "cad software": 5,
}

WORKFLOW_SIGNALS = {
    "3d modelling": 5, "3d modeling": 5, "parametric design": 5,
    "assembly design": 5, "part design": 5, "sheet metal design": 6,
    "weldment design": 6, "surface modelling": 5, "reverse engineering": 5,
    "fea analysis": 6, "finite element analysis": 6, "stress analysis": 5,
    "cfd simulation": 5, "motion analysis": 5, "rendering": 3,
    "exploded view": 5, "bill of materials": 4, "bom": 3,
    "engineering drawing": 5, "technical drawing": 5, "drg": 3,
    "design for manufacturing": 5, "dfm": 4, "tolerance analysis": 5,
    "geometric dimensioning": 5, "gd&t": 6,
}

JOB_ROLE_SIGNALS = {
    "cad engineer": 8, "cad designer": 8, "cad technician": 7,
    "design engineer": 6, "mechanical design engineer": 7,
    "product design engineer": 7, "r&d engineer": 5,
    "draughtsman": 6, "draftsman": 6, "detailer": 5,
    "tool designer": 7, "jig and fixture designer": 7,
    "mould designer": 7, "mold designer": 7,
    "mechanical engineer": 4, "product engineer": 4,
}

SECTOR_SIGNALS = {
    "injection moulding": 7, "injection molding": 7,
    "tool and die": 7, "tooling": 6, "precision engineering": 5,
    "sheet metal fabrication": 6, "metal fabrication": 5,
    "oem components": 5, "cnc machining": 6, "cnc components": 6,
    "aerospace components": 7, "automotive components": 7,
    "defence components": 7, "medical devices": 6,
    "industrial equipment": 5, "pump manufacturer": 6,
    "valve manufacturer": 6, "gear manufacturer": 6,
    "hydraulics": 5, "pneumatics": 5, "robotics": 6,
}

GENERAL_SIGNALS = {
    "manufacturing": 1, "engineering": 1, "fabrication": 2,
    "machining": 3, "precision": 2, "prototype": 3,
    "production": 1, "quality": 1, "iso certified": 2,
}

CAD_FILE_EXTENSIONS = {
    ".sldprt", ".sldasm", ".slddrw", ".dwg", ".dxf",
    ".step", ".stp", ".iges", ".igs", ".stl", ".obj"
}

# --- COMPILED REGEX PATTERNS (MODULE LEVEL FOR PERFORMANCE) ---

EMAIL_REGEX = re.compile(r'[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}')

# Indian phone patterns (Mobile, Landline with area codes, +91 prefixes)
PHONE_MOBILE_REGEX = re.compile(r'(?:\+91|0091|91)?[\s\-]?[6-9]\d{9}')
PHONE_LANDLINE_REGEX = re.compile(r'0\d{2,4}[\s\-]?\d{6,8}')

# Address keyword matching triggers
ADDRESS_LABEL_REGEX = re.compile(r'(?:address|location|reach\s*us|head\s*office|corp\s*office)\s*[:\-]*\s*(.+)', re.IGNORECASE)

# Job parsing triggers
JOB_CLASS_REGEX = re.compile(r'(?:job|career|vacancy|opening|position)', re.IGNORECASE)
JOB_TITLE_KEYWORDS = {"opening", "position", "vacancy", "hiring", "careers", "recruitment", "engineer", "designer", "developer"}

# CAD terms for image Alt text filtration
CAD_IMAGE_REGEX = re.compile(r'(?:solidworks|autocad|catia|cad|design|engineering|3d|technical)', re.IGNORECASE)

# Split sentences cleanly
SENTENCE_SPLIT_REGEX = re.compile(r'(?<=[.!?])\s+')


# --- DATACLASSES ---

@dataclass
class KeywordHit:
    keyword: str
    weight: int
    category: str          # "direct" | "cad_tool" | "workflow" | "job_role" | "sector" | "general"
    found_in: str          # "title" | "heading" | "meta" | "body" | "pdf" | "job_listing"
    context: str           # the sentence containing the keyword (for evidence display)


@dataclass
class SignalBundle:
    # Company identity
    company_name: str
    domain: str
    root_url: str
    
    # Page metadata (from highest-priority page)
    page_title: str
    meta_description: str
    headings: List[str]           # all h1–h3 across all pages, deduplicated
    
    # Keyword analysis
    keyword_hits: List[KeywordHit]
    keyword_score: float          # 0–100, normalised
    top_keywords: List[str]       # top 10 keyword matches for display
    
    # Job listings
    job_listings: List[str]       # extracted job title/description strings
    has_cad_job_listing: bool     # True if any JOB_ROLE_SIGNAL found in jobs
    
    # CAD signals
    cad_tools_mentioned: List[str]   # unique CAD tool names found
    cad_files_found: List[str]       # URLs with CAD file extensions
    direct_solidworks_mention: bool
    
    # Contact info
    contact_phone: Optional[str]
    contact_email: Optional[str]
    contact_address: Optional[str]
    
    # Sector detection
    detected_sector: str              # best guess based on sector signal hits
    
    # Content for AI
    best_body_text: str               # most signal-dense page body (max 3000 chars)
    pdf_summary: str                  # combined PDF text (max 2000 chars)
    all_headings_text: str            # joined headings across all pages
    job_listings_text: str            # joined job listing text
    image_alt_texts: List[str]        # all img alt attributes collected
    
    # Stats
    total_pages_analysed: int
    total_pdf_pages_read: int

    def to_dict(self) -> Dict[str, Any]:
        """
        Custom plain-dictionary serializer for SignalBundle to ensure full JSON serializability.
        """
        data = asdict(self)
        # Convert nested KeywordHit objects to plain dicts
        data["keyword_hits"] = [asdict(hit) for hit in self.keyword_hits]
        return data


# --- COMPONENT EXTRACTOR IMPLEMENTATIONS ---

def extract_company_name(scraped_site: ScrapedSite) -> str:
    """
    Try in order:
    1. og:site_name meta tag on homepage
    2. <title> tag on homepage (strip ' | About', ' - Home', etc.)
    3. First <h1> tag on homepage
    4. Domain name with capitalisation (strip www. and TLD)
    Return best result found.
    """
    if not scraped_site.pages:
        return "Unknown Company"

    # Find the homepage ScrapedPage (usually root_url match or first item)
    homepage = scraped_site.pages[0]
    for p in scraped_site.pages:
        if p.url == scraped_site.root_url:
            homepage = p
            break

    soup = BeautifulSoup(homepage.html, "lxml")

    # 1. Parse og:site_name
    og_site = soup.find("meta", attrs={"property": "og:site_name"}) or soup.find("meta", attrs={"name": "og:site_name"})
    if og_site and og_site.get("content"):
        val = str(og_site.get("content")).strip()
        if val:
            return val

    # 2. Parse title and clean typical suffixes
    if homepage.title:
        title = homepage.title.strip()
        # Suffix patterns commonly added by CMS / SEO
        suffix_patterns = [
            r"\s*\|\s*.*",
            r"\s*-\s*.*",
            r"\s*:\s*.*",
            r"\s*—\s*.*",
            r"\b(?:Home|About|Contact|Services|Capabilities|Products)\b.*"
        ]
        cleaned_title = title
        for pat in suffix_patterns:
            cleaned_title = re.sub(pat, "", cleaned_title, flags=re.IGNORECASE).strip()
        if cleaned_title and len(cleaned_title) > 2:
            return cleaned_title

    # 3. First <h1> tag on homepage
    h1_tag = soup.find("h1")
    if h1_tag:
        h1_text = h1_tag.get_text().strip()
        if h1_text and len(h1_text) > 2 and len(h1_text) < 50:
            return h1_text

    # 4. Fallback: Domain name capitalization
    domain = scraped_site.domain
    # Strip www. and TLD
    domain_clean = re.sub(r'^(?:www\.)?', '', domain)
    domain_clean = re.sub(r'\.[a-z]{2,}(?:\.[a-z]{2,})?$', '', domain_clean, flags=re.IGNORECASE)
    
    # Capitalize parts
    parts = re.split(r'[\-_]', domain_clean)
    capitalized = " ".join([p.capitalize() for p in parts if p])
    if capitalized:
        return capitalized

    return "Business Lead"


def extract_contact_info(scraped_site: ScrapedSite) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Returns (phone, email, address).
    Searches across all pages but prioritises /contact, /about, /reach-us pages.
    """
    email_match: Optional[str] = None
    phone_match: Optional[str] = None
    address_match: Optional[str] = None

    # Helper: Prioritize contact pages in index sorting
    pages_sorted = []
    for p in scraped_site.pages:
        # Boost priority of contact pages
        path = urllib.parse.urlparse(p.url).path.lower()
        if "contact" in path or "reach" in path or "about" in path:
            pages_sorted.insert(0, p)
        else:
            pages_sorted.append(p)

    for page in pages_sorted:
        soup = BeautifulSoup(page.html, "lxml")
        body_text = page.text_content

        # 1. Harvest Email
        if not email_match:
            emails = EMAIL_REGEX.findall(body_text)
            if emails:
                # Select the first clean and unique email matching standard domain-like formats
                for e in emails:
                    if not any(ext in e.lower() for ext in [".png", ".jpg", ".gif", ".svg"]):
                        email_match = e.strip()
                        break

        # 2. Harvest Phone
        if not phone_match:
            # Check mobile patterns
            mobiles = PHONE_MOBILE_REGEX.findall(body_text)
            if mobiles:
                phone_match = mobiles[0].strip()
            else:
                # Check landlines
                landlines = PHONE_LANDLINE_REGEX.findall(body_text)
                if landlines:
                    phone_match = landlines[0].strip()

        # 3. Harvest Address
        if not address_match:
            # First look at structured JSON-LD Address markup
            for script in soup.find_all("script", type="application/ld+json"):
                try:
                    schema = json.loads(script.string)
                    # Support both standard schema and graph layers
                    graph = schema.get("@graph", [schema]) if isinstance(schema, dict) else []
                    if isinstance(schema, list):
                        graph = schema
                        
                    for item in graph:
                        if not isinstance(item, dict):
                            continue
                        address_obj = item.get("address") or item.get("location", {}).get("address")
                        if address_obj:
                            if isinstance(address_obj, str):
                                address_match = address_obj.strip()
                                break
                            elif isinstance(address_obj, dict):
                                street = address_obj.get("streetAddress", "")
                                locality = address_obj.get("addressLocality", "")
                                region = address_obj.get("addressRegion", "")
                                postal = address_obj.get("postalCode", "")
                                country = address_obj.get("addressCountry", "")
                                parts = [p for p in [street, locality, region, postal, country] if p]
                                if parts:
                                    address_match = ", ".join([str(p).strip() for p in parts])
                                    break
                except Exception:
                    pass
                if address_match:
                    break

        # Suffix-regex address search fallback in page paragraphs/divs
        if not address_match:
            for line in body_text.splitlines():
                line = line.strip()
                if len(line) > 15 and len(line) < 150:
                    lbl = ADDRESS_LABEL_REGEX.search(line)
                    if lbl:
                        address_match = lbl.group(1).strip()
                        break

    return phone_match, email_match, address_match


def extract_job_listings(scraped_site: ScrapedSite) -> List[str]:
    """
    Look for job listing patterns across all pages:
    - <div class="job">, <div class="career">, <div class="vacancy">
    - Any element containing "opening", "position", "vacancy", "we are hiring"
    - Look specifically on pages whose URL contains: career, job, hiring, vacancy
    Limit to 20 listings max.
    """
    listings = []
    seen_listings: Set[str] = set()

    for page in scraped_site.pages:
        path = urllib.parse.urlparse(page.url).path.lower()
        is_career_page = any(kw in path for kw in ["career", "job", "hiring", "vacancy", "join"])

        soup = BeautifulSoup(page.html, "lxml")

        # Select potential elements
        candidates = []
        
        # 1. Search tags by class / ID
        for tag in soup.find_all(class_=JOB_CLASS_REGEX) + soup.find_all(id=JOB_CLASS_REGEX):
            if tag.name not in ["body", "html", "script", "style"]:
                candidates.append(tag)

        # 2. Search tags by headers/content
        for header in soup.find_all(["h1", "h2", "h3", "h4", "h5", "li"]):
            txt = header.get_text().strip()
            if any(term in txt.lower() for term in ["opening", "vacancy", "position", "we are hiring", "hiring for"]):
                # Add parent or sibling context
                parent = header.parent
                if parent and parent.name not in ["body", "html"]:
                    candidates.append(parent)
                else:
                    candidates.append(header)

        # Process found elements
        for block in candidates:
            # Extract plain text
            text = " ".join(block.get_text(separator=" ").split())
            if not text or len(text) < 15 or len(text) > 300:
                continue

            # Standardize listing text
            if text in seen_listings:
                continue
            
            # Simple keyword relevance filter to ensure it's a listing
            words = set(text.lower().split())
            if not words.intersection(JOB_TITLE_KEYWORDS):
                continue

            seen_listings.add(text)
            listings.append(text)
            
            if len(listings) >= 20:
                return listings

    # If career page is active but elements weren't matches, split by list elements or paragraphs
    if not listings:
        for page in scraped_site.pages:
            path = urllib.parse.urlparse(page.url).path.lower()
            if any(kw in path for kw in ["career", "job", "vacancy"]):
                soup = BeautifulSoup(page.html, "lxml")
                for li in soup.find_all("li"):
                    txt = " ".join(li.get_text(separator=" ").split())
                    if len(txt) > 20 and len(txt) < 120 and any(k in txt.lower() for k in ["engineer", "designer", "technician", "cad"]):
                        if txt not in seen_listings:
                            seen_listings.add(txt)
                            listings.append(txt)
                            if len(listings) >= 20:
                                return listings

    return listings


def score_keywords(text: str, source: str, all_hits: List[KeywordHit]) -> float:
    """
    Scan text for all signal dictionaries.
    Case-insensitive matching, extracting containing sentence as context.
    Avoids double-counting the SAME keyword in the SAME text block.
    """
    if not text:
        return 0.0

    raw_score = 0.0
    text_lower = text.lower()
    
    # Split text into sentences for context
    sentences = SENTENCE_SPLIT_REGEX.split(text)
    
    # Boost multipliers based on source location
    multipliers = {
        "title": 2.0,
        "heading": 2.0,
        "pdf": 1.5,
        "job_listing": 1.8,
        "meta": 1.0,
        "body": 1.0
    }
    mult = multipliers.get(source, 1.0)

    # Categories to iterate
    categories = [
        ("direct", DIRECT_SIGNALS),
        ("cad_tool", CAD_TOOL_SIGNALS),
        ("workflow", WORKFLOW_SIGNALS),
        ("job_role", JOB_ROLE_SIGNALS),
        ("sector", SECTOR_SIGNALS),
        ("general", GENERAL_SIGNALS)
    ]

    matched_keywords_this_block: Set[str] = set()

    for cat_name, signal_dict in categories:
        for keyword, weight in signal_dict.items():
            # Strict boundary check or plain word search
            # We use standard word bounds or simple substring search for phrases like "dassault systèmes"
            if keyword in text_lower:
                if keyword in matched_keywords_this_block:
                    continue  # Avoid double-counting in the same text block
                    
                matched_keywords_this_block.add(keyword)

                # Extract context sentence
                context = ""
                for s in sentences:
                    if keyword in s.lower():
                        context = s.strip()
                        # Clean multiple whitespaces
                        context = " ".join(context.split())
                        break

                # If no clean sentence context, fallback
                if not context:
                    context = f"Found keyword '{keyword}' in {source}."

                # Calculate hit score
                raw_score += weight * mult

                # Create KeywordHit
                all_hits.append(KeywordHit(
                    keyword=keyword,
                    weight=weight,
                    category=cat_name,
                    found_in=source,
                    context=context
                ))

    return raw_score


def normalise_keyword_score(raw_score: float) -> float:
    """
    Normalise raw score to 0–100 scale.
    Use: min(raw_score / 150 * 100, 100)
    """
    return min((raw_score / 150.0) * 100.0, 100.0)


def detect_sector(hits: List[KeywordHit]) -> str:
    """
    Count sector signal hits. Return the sector with most hits.
    If no sector signals found, return "General manufacturing / engineering".
    """
    sector_counts: Dict[str, int] = {}
    
    # Read sector hits
    for hit in hits:
        if hit.category == "sector":
            sector_counts[hit.keyword] = sector_counts.get(hit.keyword, 0) + 1

    if not sector_counts:
        return "General manufacturing / engineering"

    # Find the keyword with highest match density
    best_keyword = max(sector_counts, key=sector_counts.get) # type: ignore

    # Human-readable labels mapping
    mapping = {
        "injection moulding": "Injection Moulding",
        "injection molding": "Injection Molding",
        "tool and die": "Tool & Die Manufacturing",
        "tooling": "Tooling & Mold Design",
        "precision engineering": "Precision Engineering",
        "sheet metal fabrication": "Sheet Metal Fabrication",
        "metal fabrication": "Metal Fabrication",
        "oem components": "OEM Components Manufacturing",
        "cnc machining": "CNC Precision Machining",
        "cnc components": "CNC Component Manufacturing",
        "aerospace components": "Aerospace Manufacturing",
        "automotive components": "Automotive Components",
        "defence components": "Defense Engineering",
        "medical devices": "Medical Devices Manufacturing",
        "industrial equipment": "Industrial Equipment Manufacturing",
        "pump manufacturer": "Pump Manufacturing",
        "valve manufacturer": "Valve Manufacturing",
        "gear manufacturer": "Gear Manufacturing",
        "hydraulics": "Hydraulics & Fluid Dynamics",
        "pneumatics": "Pneumatics Systems",
        "robotics": "Robotics & Automation Systems"
    }

    return mapping.get(best_keyword, best_keyword.capitalize())


def select_best_body_text(scraped_site: ScrapedSite, max_chars: int = 3000) -> str:
    """
    Score each page's text_content by keyword density (count signal hits).
    Return the text_content of the highest-scoring page, truncated to max_chars.
    Prefer pages from TIER 1-3 (careers, products, engineering).
    """
    if not scraped_site.pages:
        return ""

    page_scores = []
    
    for p in scraped_site.pages:
        path = urllib.parse.urlparse(p.url).path.lower()
        
        # Quick keywords check to calculate density score
        hits_count = 0
        text_lower = p.text_content.lower()
        
        # Combine signals to count total hits density
        all_signals = list(DIRECT_SIGNALS.keys()) + list(CAD_TOOL_SIGNALS.keys()) + list(WORKFLOW_SIGNALS.keys())
        for kw in all_signals:
            if kw in text_lower:
                hits_count += 1

        # Multiplier boosts for high priority tiers
        boost = 1.0
        if any(term in path for term in ["career", "job", "hiring"]):
            boost = 1.5
        elif any(term in path for term in ["product", "service", "capability"]):
            boost = 1.3
        elif any(term in path for term in ["engineering", "design", "technical"]):
            boost = 1.4

        final_score = hits_count * boost
        page_scores.append((p.text_content, final_score))

    # Sort pages by score descending
    page_scores.sort(key=lambda item: item[1], reverse=True)
    best_text = page_scores[0][0]

    # Clean whitespace and repeated newlines
    cleaned_text = re.sub(r'\n+', '\n', best_text)
    cleaned_text = " ".join(cleaned_text.split())

    return cleaned_text[:max_chars]


def extract_image_signals(scraped_site: ScrapedSite) -> List[str]:
    """
    Collect all img alt attributes across all pages.
    Also check img src filenames (basename without extension).
    Filter: return only those containing cad-relevant terms. Limit 30 max.
    """
    alt_signals: Set[str] = set()

    for page in scraped_site.pages:
        soup = BeautifulSoup(page.html, "lxml")
        
        # Parse img alt and src filenames
        for img in soup.find_all("img"):
            alt = img.get("alt", "").strip()
            src = img.get("src", "").strip()

            # 1. Evaluate Alt
            if alt and len(alt) > 2 and len(alt) < 100:
                if CAD_IMAGE_REGEX.search(alt):
                    alt_signals.add(alt)

            # 2. Evaluate Image Src File Name
            if src:
                filename = os.path.basename(src)
                name_only, _ = os.path.splitext(filename)
                # Replace underscores/dashes with spaces for matching
                name_clean = " ".join(re.split(r'[\-_]', name_only))
                if len(name_clean) > 3 and len(name_clean) < 60:
                    if CAD_IMAGE_REGEX.search(name_clean):
                        alt_signals.add(name_clean)

            if len(alt_signals) >= 30:
                return list(alt_signals)

    return list(alt_signals)


# --- MAIN EXTRACTOR FUNCTION ---

async def extract_signals(scraped_site: ScrapedSite) -> SignalBundle:
    """
    Master signal extraction function. Runs all component extractors and builds SignalBundle.
    """
    # 0. Handle empty ScrapedSite gracefully
    if not scraped_site.pages:
        return SignalBundle(
            company_name="Unknown Company",
            domain=scraped_site.domain,
            root_url=scraped_site.root_url,
            page_title="",
            meta_description="",
            headings=[],
            keyword_hits=[],
            keyword_score=0.0,
            top_keywords=[],
            job_listings=[],
            has_cad_job_listing=False,
            cad_tools_mentioned=[],
            cad_files_found=[],
            direct_solidworks_mention=False,
            contact_phone=None,
            contact_email=None,
            contact_address=None,
            detected_sector="General manufacturing / engineering",
            best_body_text="",
            pdf_summary="",
            all_headings_text="",
            job_listings_text="",
            image_alt_texts=[],
            total_pages_analysed=0,
            total_pdf_pages_read=0
        )

    # 1. Extract Company Name
    company_name = extract_company_name(scraped_site)

    # 2. Extract Contact Info
    phone, email, address = extract_contact_info(scraped_site)

    # 3. Extract Job Listings
    job_listings = extract_job_listings(scraped_site)

    # 4. Score Keywords across all texts
    keyword_hits: List[KeywordHit] = []
    raw_keyword_score = 0.0

    # Accumulate head metadata across pages (Homepage prioritized first)
    root_page = scraped_site.pages[0]
    for p in scraped_site.pages:
        if p.url == scraped_site.root_url:
            root_page = p
            break

    # Gather distinct headings
    all_headings_set: Set[str] = set()
    for p in scraped_site.pages:
        all_headings_set.update(p.headings)
    headings_list = list(all_headings_set)

    # Score Meta Description and Title
    raw_keyword_score += score_keywords(root_page.title, "title", keyword_hits)
    raw_keyword_score += score_keywords(root_page.meta_description, "meta", keyword_hits)

    # Score Headings
    for head in headings_list:
        raw_keyword_score += score_keywords(head, "heading", keyword_hits)

    # Score Body Text on all pages
    for p in scraped_site.pages:
        raw_keyword_score += score_keywords(p.text_content, "body", keyword_hits)

    # Score PDF Content
    total_pdf_pages = 0
    pdf_text_elements = []
    for pdf_url, text in scraped_site.pdf_texts.items():
        if text:
            raw_keyword_score += score_keywords(text, "pdf", keyword_hits)
            pdf_text_elements.append(text)
            # Estimate pages from length or newline division
            total_pdf_pages += max(1, text.count("\n") // 30)
    pdf_summary_raw = "\n".join(pdf_text_elements)

    # Score Job Listings
    job_listings_text = "\n".join(job_listings)
    raw_keyword_score += score_keywords(job_listings_text, "job_listing", keyword_hits)

    # Normalize score
    normalized_score = normalise_keyword_score(raw_keyword_score)

    # 5. Detect Sector
    sector = detect_sector(keyword_hits)

    # 6. Select Best Body Text
    best_body = select_best_body_text(scraped_site, max_chars=3000)

    # 7. Detect Direct SolidWorks / CAD tool / CAD Files mentions
    direct_sw_mention = False
    cad_tools_set: Set[str] = set()
    cad_files_set: Set[str] = set()
    has_cad_job = False

    for hit in keyword_hits:
        # direct
        if hit.category == "direct" and "solidworks" in hit.keyword.lower():
            direct_sw_mention = True
        # cad tool
        if hit.category == "cad_tool":
            # Map keyword standard names
            cad_tools_set.add(hit.keyword.upper())
        # jobs
        if hit.category == "job_role" and hit.found_in == "job_listing":
            has_cad_job = True

    # 8. Accumulate CAD Files discovered
    for p in scraped_site.pages:
        cad_files_set.update(p.cad_file_links)

    # 10. Extract ALT image attributes
    alt_images = extract_image_signals(scraped_site)

    # Deduplicate keyword hits for top displays (Sort by weight descending, max 10)
    hit_counts: Dict[str, Tuple[int, str]] = {}
    for hit in keyword_hits:
        kw = hit.keyword.title()
        curr_count, cat = hit_counts.get(kw, (0, hit.category))
        hit_counts[kw] = (curr_count + 1, cat)

    sorted_kws = sorted(hit_counts.items(), key=lambda item: item[1][0] * (10 if item[1][1] == "direct" else 1), reverse=True)
    top_10_keywords = [item[0] for item in sorted_kws[:10]]

    # Combined texts clean truncations
    pdf_summary = " ".join(pdf_summary_raw.split())[:2000]
    headings_joined = " | ".join(headings_list)

    return SignalBundle(
        company_name=company_name,
        domain=scraped_site.domain,
        root_url=scraped_site.root_url,
        page_title=root_page.title,
        meta_description=root_page.meta_description,
        headings=headings_list,
        keyword_hits=keyword_hits,
        keyword_score=normalized_score,
        top_keywords=top_10_keywords,
        job_listings=job_listings,
        has_cad_job_listing=has_cad_job,
        cad_tools_mentioned=list(cad_tools_set),
        cad_files_found=list(cad_files_set),
        direct_solidworks_mention=direct_sw_mention,
        contact_phone=phone,
        contact_email=email,
        contact_address=address,
        detected_sector=sector,
        best_body_text=best_body,
        pdf_summary=pdf_summary,
        all_headings_text=headings_joined,
        job_listings_text=job_listings_text,
        image_alt_texts=alt_images,
        total_pages_analysed=len(scraped_site.pages),
        total_pdf_pages_read=total_pdf_pages
    )
