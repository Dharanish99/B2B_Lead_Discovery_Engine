import asyncio
import base64
import json
import logging
import re
import time
from dataclasses import dataclass, asdict
from typing import List, Dict, Tuple, Optional, Any

import httpx
from openai import AsyncOpenAI, APIError, RateLimitError

from app.config import settings
from app.core.extractor import SignalBundle

logger = logging.getLogger(__name__)

# --- SCORING PROMPT TEMPLATE ---

SCORING_PROMPT = """
You are an expert B2B sales analyst evaluating whether a company is
a strong prospect for purchasing SolidWorks CAD software by Dassault Systèmes.

SolidWorks is used by: mechanical engineers, product designers, tool & die makers,
injection mould manufacturers, sheet metal fabricators, precision CNC machining firms,
aerospace/automotive/defence component suppliers, pump & valve manufacturers, and any
company that designs physical products in 3D before manufacturing them.

A company scores HIGH if they:
- Directly mention SolidWorks or a competing CAD tool (AutoCAD, CATIA, Creo, etc.)
- Have job listings requiring CAD skills
- Manufacture designed/engineered products (not just trade or service)
- Link to or mention CAD files (.sldprt, .step, .dwg)
- Show deep engineering vocabulary (FEA, GD&T, parametric design, assembly design)

A company scores LOW if they:
- Are a trader, distributor, or reseller of physical goods (no design needed)
- Are a service company (IT, consulting, restaurant, retail)
- Mention only generic "manufacturing" with no design/engineering vocabulary
- Are too small to have an engineering team (sole trader, micro business)

COMPANY SIGNALS:
Company name: {company_name}
Domain: {domain}
Pre-computed keyword score: {keyword_score}/100
Detected sector: {detected_sector}
Direct SolidWorks mention: {direct_solidworks_mention}
CAD tools found: {cad_tools_found}
CAD files linked: {cad_files_found}
Job roles found: {job_roles_found}
Has CAD job listing: {has_cad_job_listing}

PAGE TITLE: {page_title}
META DESCRIPTION: {meta_description}
KEY HEADINGS: {headings}

BODY CONTENT (most signal-dense page):
{best_body_text}

JOB LISTINGS FOUND:
{job_listings_text}

PDF CONTENT EXTRACTED:
{pdf_summary}

IMAGE ALT TEXTS (filtered for relevance):
{image_alt_texts}

SCORING TASK:
Analyse all signals above. Return a JSON object with exactly these fields:
{{
  "score": <integer 1-10>,
  "confidence": <"high" | "medium" | "low">,
  "sector": "<concise sector name, e.g. Precision CNC Machining>",
  "reasoning": "<2-3 sentence explanation of why this score was given>",
  "evidence": ["<exact quote from content above>", "<exact quote>", ...],
  "direct_cad_mention": <true | false>,
  "cad_tools_found": ["<tool name>", ...],
  "job_roles_found": ["<role title>", ...],
  "buy_likelihood": "<High | Medium | Low | Very Low>"
}}

Scoring guide:
9-10: Direct SolidWorks mention OR CAD job listing OR CAD file link found
7-8:  Competing CAD tool mentioned OR strong engineering design vocabulary
5-6:  Precision/CNC manufacturing sector, design capability strongly implied
3-4:  General manufacturing, some engineering, no clear design signals
1-2:  Trader, service company, or unrelated sector

CRITICAL RULES:
- evidence must contain ONLY exact quotes from the content provided above
- Do not hallucinate company details not present in the content
- If content is sparse, give a lower confidence rating, not a higher score
- Return ONLY valid JSON. No preamble, no explanation outside the JSON object.
"""


@dataclass
class ScoringResult:
    score: float              # 1.0–10.0
    confidence: str           # "high" | "medium" | "low"
    sector: str
    reasoning: str
    evidence: List[str]
    direct_cad_mention: bool
    cad_tools_found: List[str]
    job_roles_found: List[str]
    buy_likelihood: str
    model_used: str           # which model actually scored it
    tokens_used: int
    error: Optional[str]      # None if successful


def build_prompt(signal_bundle: SignalBundle) -> str:
    """
    Fill SCORING_PROMPT template using signal_bundle fields.
    Truncates fields to fit comfortably inside token limits.
    """
    # Truncate texts to prevent token blowups
    body_trunc = signal_bundle.best_body_text[:2500] if signal_bundle.best_body_text else "No content available."
    pdf_trunc = signal_bundle.pdf_summary[:1500] if signal_bundle.pdf_summary else "No PDF content available."

    # Format headings as numbered list (max 20)
    headings_trunc = signal_bundle.headings[:20]
    headings_formatted = "\n".join(f"{i+1}. {h}" for i, h in enumerate(headings_trunc)) if headings_trunc else "No headings found."

    # Format job listings as bulleted list (max 10)
    jobs_trunc = signal_bundle.job_listings[:10]
    jobs_formatted = "\n".join(f"- {j}" for j in jobs_trunc) if jobs_trunc else "No job listings found."

    # Join image alts (max 15)
    images_trunc = signal_bundle.image_alt_texts[:15]
    images_formatted = ", ".join(images_trunc) if images_trunc else "No relevant image tags found."

    # Build signal lists
    cad_tools = ", ".join(signal_bundle.cad_tools_mentioned) if signal_bundle.cad_tools_mentioned else "None"
    cad_files = ", ".join(signal_bundle.cad_files_found) if signal_bundle.cad_files_found else "None"

    job_roles_set = set()
    for hit in signal_bundle.keyword_hits:
        if hit.category == "job_role":
            job_roles_set.add(hit.keyword.title())
    job_roles = ", ".join(job_roles_set) if job_roles_set else "None"

    # Fill prompt
    return SCORING_PROMPT.format(
        company_name=signal_bundle.company_name,
        domain=signal_bundle.domain,
        keyword_score=int(signal_bundle.keyword_score),
        detected_sector=signal_bundle.detected_sector,
        direct_solidworks_mention="Yes" if signal_bundle.direct_solidworks_mention else "No",
        cad_tools_found=cad_tools,
        cad_files_found=cad_files,
        job_roles_found=job_roles,
        has_cad_job_listing="Yes" if signal_bundle.has_cad_job_listing else "No",
        page_title=signal_bundle.page_title or "None",
        meta_description=signal_bundle.meta_description or "None",
        headings=headings_formatted,
        best_body_text=body_trunc,
        job_listings_text=jobs_formatted,
        pdf_summary=pdf_trunc,
        image_alt_texts=images_formatted
    )


async def call_groq(
    prompt: str,
    model: str = "llama-3.3-70b-versatile",
    temperature: float = 0.1,
    max_tokens: int = 800
) -> Tuple[str, int]:
    """
    Call Groq API using openai SDK with robust retry mechanics and fallback routing.
    """
    if not settings.GROQ_API_KEY:
        raise ValueError("GROQ_API_KEY settings configuration is missing.")

    # Initialize client
    client = AsyncOpenAI(
        api_key=settings.GROQ_API_KEY,
        base_url="https://api.groq.com/openai/v1"
    )

    models_to_try = [model, "llama-3.1-8b-instant"]
    latency_start = time.monotonic()
    
    for attempt, active_model in enumerate(models_to_try):
        try:
            logger.info(f"Initiating Groq LLM request (model: {active_model}, attempt: {attempt + 1})")
            
            # OpenAI compatible completions
            response = await asyncio.wait_for(
                client.chat.completions.create(
                    model=active_model,
                    messages=[
                        {"role": "system", "content": "You are a precise B2B sales analyst. Always return valid JSON only."},
                        {"role": "user", "content": prompt}
                    ],
                    temperature=temperature,
                    max_tokens=max_tokens,
                    response_format={"type": "json_object"}
                ),
                timeout=30.0
            )

            latency = time.monotonic() - latency_start
            tokens = response.usage.total_tokens if response.usage else 0
            
            logger.info(
                f"Groq API Success (model: {active_model}, "
                f"prompt_tokens: {response.usage.prompt_tokens if response.usage else 0}, "
                f"completion_tokens: {response.usage.completion_tokens if response.usage else 0}, "
                f"latency: {latency:.2f}s)"
            )

            return response.choices[0].message.content, tokens

        except RateLimitError as rle:
            logger.warning(f"Groq rate limit hit on model {active_model}: {rle}. Sleeping 5s before fallback.")
            if attempt < len(models_to_try) - 1:
                # Wait briefly and slide to fallback model
                await asyncio.sleep(5.0)
                continue
            else:
                raise rle

        except asyncio.TimeoutError as te:
            logger.error(f"Groq API request timed out (>30s) on model {active_model} - {te}")
            if attempt < len(models_to_try) - 1:
                continue
            raise te

        except APIError as ae:
            logger.exception(f"Groq API error on model {active_model} - {ae}")
            if attempt < len(models_to_try) - 1:
                continue
            raise ae

    raise APIError("Failed to retrieve content response from all attempted Groq models.")


def parse_scoring_response(raw_response: str, model_used: str, tokens_used: int) -> ScoringResult:
    """
    Parse the JSON response from the LLM cleanly and safely.
    """
    parsed_data = {}
    error_msg = None

    try:
        # 1. Try direct loading
        parsed_data = json.loads(raw_response)
    except json.JSONDecodeError:
        # 2. Extract block using regex fallback
        match = re.search(r'\{[\s\S]*\}', raw_response)
        if match:
            try:
                parsed_data = json.loads(match.group(0))
            except json.JSONDecodeError as jde:
                error_msg = f"Failed to decode regularized JSON: {jde}"
        else:
            error_msg = "No JSON object markers found in response text."

    if error_msg or not parsed_data:
        logger.error(f"Scoring response parsing failed: {error_msg}. Raw output: {raw_response}")
        return ScoringResult(
            score=1.0,
            confidence="low",
            sector="General Manufacturing",
            reasoning=f"Parsing error occurred: {error_msg or 'Empty JSON parse content'}",
            evidence=[],
            direct_cad_mention=False,
            cad_tools_found=[],
            job_roles_found=[],
            buy_likelihood="Very Low",
            model_used=model_used,
            tokens_used=tokens_used,
            error=error_msg or "Failed to parse JSON"
        )

    # 3. Safely map and sanitize fields
    try:
        # Clamps score 1-10
        raw_score = float(parsed_data.get("score", 1.0))
        clamped_score = max(1.0, min(raw_score, 10.0))

        # Sanitize confidence
        confidence = str(parsed_data.get("confidence", "low")).lower()
        if confidence not in ["high", "medium", "low"]:
            confidence = "low"

        # Sanitize buy likelihood
        buy_likelihood = str(parsed_data.get("buy_likelihood", "Very Low")).strip()
        if buy_likelihood not in ["High", "Medium", "Low", "Very Low"]:
            # Basic fallback mapping
            if clamped_score >= 8:
                buy_likelihood = "High"
            elif clamped_score >= 5:
                buy_likelihood = "Medium"
            elif clamped_score >= 3:
                buy_likelihood = "Low"
            else:
                buy_likelihood = "Very Low"

        # Safe list types
        evidence = parsed_data.get("evidence", [])
        if not isinstance(evidence, list):
            evidence = [str(evidence)] if evidence else []

        cad_tools = parsed_data.get("cad_tools_found", [])
        if not isinstance(cad_tools, list):
            cad_tools = [str(cad_tools)] if cad_tools else []

        job_roles = parsed_data.get("job_roles_found", [])
        if not isinstance(job_roles, list):
            job_roles = [str(job_roles)] if job_roles else []

        return ScoringResult(
            score=clamped_score,
            confidence=confidence,
            sector=str(parsed_data.get("sector", "General Manufacturing")).strip(),
            reasoning=str(parsed_data.get("reasoning", "No explanation provided.")).strip(),
            evidence=[str(ev).strip() for ev in evidence if ev],
            direct_cad_mention=bool(parsed_data.get("direct_cad_mention", False)),
            cad_tools_found=[str(tool).strip() for tool in cad_tools if tool],
            job_roles_found=[str(role).strip() for role in job_roles if role],
            buy_likelihood=buy_likelihood,
            model_used=model_used,
            tokens_used=tokens_used,
            error=None
        )
    except Exception as e:
        logger.exception(f"Unexpected error mapping parsed fields: {e}")
        return ScoringResult(
            score=1.0,
            confidence="low",
            sector="General Manufacturing",
            reasoning=f"Field mapping failure: {e}",
            evidence=[],
            direct_cad_mention=False,
            cad_tools_found=[],
            job_roles_found=[],
            buy_likelihood="Very Low",
            model_used=model_used,
            tokens_used=tokens_used,
            error=str(e)
        )


async def score_company(signal_bundle: SignalBundle) -> ScoringResult:
    """
    Main scoring orchestrator executing full LLM evaluation flow.
    """
    # Safeguard check for missing API Key
    if not settings.GROQ_API_KEY or settings.GROQ_API_KEY == "your-groq-api-key-here":
        logger.warning("GROQ_API_KEY setting is missing or unconfigured. Skipping LLM Call.")
        return ScoringResult(
            score=0.0,
            confidence="low",
            sector="General Manufacturing",
            reasoning="Scoring skipped. No valid Groq API key configured in engine environment.",
            evidence=[],
            direct_cad_mention=False,
            cad_tools_found=[],
            job_roles_found=[],
            buy_likelihood="Very Low",
            model_used="None",
            tokens_used=0,
            error="No API key configured"
        )

    try:
        # 1. Build prompt
        prompt = build_prompt(signal_bundle)

        # 2. Call Groq
        model = "llama-3.3-70b-versatile"
        raw_response, tokens = await call_groq(prompt, model=model)

        # 3. Parse output
        result = parse_scoring_response(raw_response, model, tokens)

        # 4. Mandatory hard evidence boosters to override and safeguard under-scoring
        original_score = result.score
        boosted = False

        if signal_bundle.direct_solidworks_mention and result.score < 9.0:
            result.score = max(result.score, 9.0)
            boosted = True
        
        if len(signal_bundle.cad_files_found) > 0 and result.score < 8.0:
            result.score = max(result.score, 8.0)
            boosted = True

        if signal_bundle.has_cad_job_listing and result.score < 8.0:
            result.score = max(result.score, 8.0)
            boosted = True

        if boosted:
            # Sync buy likelihood with updated score
            if result.score >= 8.0:
                result.buy_likelihood = "High"
            logger.info(f"Applying mandatory hard evidence boost for {signal_bundle.company_name} (original: {original_score} -> boosted: {result.score})")

        logger.info(
            f"Successfully evaluated {signal_bundle.company_name}: "
            f"Score={result.score}, Confidence={result.confidence}, Model={result.model_used}"
        )
        return result

    except Exception as e:
        logger.exception(f"Unexpected error during lead scoring for {signal_bundle.company_name}")
        return ScoringResult(
            score=1.0,
            confidence="low",
            sector="General Manufacturing",
            reasoning=f"Execution crash: {e}",
            evidence=[],
            direct_cad_mention=False,
            cad_tools_found=[],
            job_roles_found=[],
            buy_likelihood="Very Low",
            model_used="None",
            tokens_used=0,
            error=str(e)
        )


async def analyse_image_with_vision(image_url: str) -> str:
    """
    Query Groq Vision model for image certification or logos analysis.
    """
    if not settings.GROQ_API_KEY:
        return ""

    # Parse filename triggers
    filename = image_url.split("/")[-1].lower()
    triggers = ["cert", "logo", "badge", "award", "partner", "iso", "quality"]
    if not any(t in filename for t in triggers):
        return ""

    try:
        logger.info(f"Downloading trigger image for Llama Vision analysis: {image_url}")
        
        # Download image
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(image_url)
            if resp.status_code >= 400:
                return ""
            image_data = resp.content

        # base64 representation
        base64_image = base64.b64encode(image_data).decode("utf-8")
        
        # Infer image format extension
        mime_type = "image/jpeg"
        if filename.endswith(".png"):
            mime_type = "image/png"
        elif filename.endswith(".gif"):
            mime_type = "image/gif"
        elif filename.endswith(".webp"):
            mime_type = "image/webp"

        vision_client = AsyncOpenAI(
            api_key=settings.GROQ_API_KEY,
            base_url="https://api.groq.com/openai/v1"
        )

        response = await asyncio.wait_for(
            vision_client.chat.completions.create(
                model="llama-3.2-11b-vision-preview",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": "Does this image show any indication that this company uses CAD software, engineering design tools, SolidWorks, AutoCAD, or designs/manufactures physical products? Answer in one sentence."
                            },
                            {
                                "type": "image_url",
                                "image_url": {
                                    "url": f"data:{mime_type};base64,{base64_image}"
                                }
                            }
                        ]
                    }
                ],
                max_tokens=150,
                temperature=0.1
            ),
            timeout=20.0
        )

        ans = response.choices[0].message.content.strip()
        logger.info(f"Llama Vision response for {filename}: {ans}")
        return ans

    except Exception as e:
        logger.error(f"Error executing Llama Vision analysis on image {image_url}: {e}")
        return ""


# --- UNIT TESTING CONNECTIVITY FLOW ---

if __name__ == "__main__":
    # Create simple mock SignalBundle for test runs
    mock_bundle = SignalBundle(
        company_name="Apex Precision Engineering",
        domain="apex-precision.com",
        root_url="https://apex-precision.com",
        page_title="Apex Precision - CNC Machining & Tool and Die Manufacturing Services",
        meta_description="Leading injection molding, die castings, and solidworks sheet metal design shop.",
        headings=["Precision Milling", "Engineering CAD/CAM Design Capabilities", "Careers"],
        keyword_hits=[],
        keyword_score=85.0,
        top_keywords=["Solidworks", "Precision CNC", "Tool & Die"],
        job_listings=["CAD Design Engineer - Experience with SolidWorks Assembly design required"],
        has_cad_job_listing=True,
        cad_tools_mentioned=["SOLIDWORKS", "AUTOCAD"],
        cad_files_found=["/assets/drawings/housing.sldprt"],
        direct_solidworks_mention=True,
        contact_phone="+91-9876543210",
        contact_email="sales@apex-precision.com",
        contact_address="Sector 5, Industrial Area, Coimbatore, India",
        detected_sector="Precision Engineering Services",
        best_body_text="Welcome to Apex Precision. We manufacture bespoke toolings and die cast molds. Our engineering drawing floor utilises SolidWorks to design parts, parametric assembly modules, and perform FEA/stress analysis on components prior to tool setup.",
        pdf_summary="DRAFT DRAWING SPECIFICATIONS - Parametric weldment layout sheet detailing assembly configurations.",
        all_headings_text="Precision Milling | Engineering CAD/CAM Design | Careers",
        job_listings_text="CAD Design Engineer vacancy Coimbatore",
        image_alt_texts=["Coimbatore factory workshop shopfloor tooling injection moldings", "SolidWorks 3D model mold assembly housing design drawing"],
        total_pages_analysed=3,
        total_pdf_pages_read=1
    )

    async def run_test():
        # Setup logging output to console
        logging.basicConfig(level=logging.INFO)
        logger.info("Executing mock signal scorer test...")
        
        # Override configuration settings momentarily to read system variables directly if available
        if not settings.GROQ_API_KEY or settings.GROQ_API_KEY == "your-groq-api-key-here":
            env_key = os.environ.get("GROQ_API_KEY")
            if env_key:
                settings.GROQ_API_KEY = env_key

        res = await score_company(mock_bundle)
        print("\n=== SCORING RESULT ===")
        print(f"Company: {mock_bundle.company_name}")
        print(f"Score: {res.score}/10")
        print(f"Confidence: {res.confidence}")
        print(f"Sector: {res.sector}")
        print(f"Reasoning: {res.reasoning}")
        print(f"Buy Likelihood: {res.buy_likelihood}")
        print(f"Evidence: {res.evidence}")
        print(f"Direct CAD Mention: {res.direct_cad_mention}")
        print(f"CAD Tools Found: {res.cad_tools_found}")
        print(f"Model Used: {res.model_used}")
        print(f"Tokens Used: {res.tokens_used}")
        print(f"Errors: {res.error}")

    asyncio.run(run_test())
