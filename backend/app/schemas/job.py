import uuid
from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, Field, field_validator


class JobCreate(BaseModel):
    """
    Schema for creating a new lead scraping and discovery job.
    Accepts either a direct company URL or a platform URL (IndiaMART, Tradeindia, etc.)
    """
    url: str = Field(..., description="The target URL — a company site OR a platform like IndiaMART")
    product: str = Field(default="SolidWorks", description="The software product to evaluate purchase likelihood for")
    location: str = Field(default="Coimbatore", description="Geographic region to filter companies by")
    max_results: int = Field(default=20, ge=1, le=100, description="Max companies to harvest and deep-score (platform mode only)")

    @field_validator("url")
    @classmethod
    def validate_url_protocol(cls, value: str) -> str:
        """
        Validates that the target URL starts with http:// or https://.
        """
        cleaned = value.strip()
        if not (cleaned.startswith("http://") or cleaned.startswith("https://")):
            raise ValueError("URL must start with 'http://' or 'https://'")
        return cleaned


class JobResponse(BaseModel):
    """
    Immediate return payload upon successful job queuing.
    Includes detected platform info so the frontend can show an instant confirmation message.
    """
    job_id: uuid.UUID
    status: str
    input_mode: str = "direct"
    platform_detected: Optional[str] = None  # e.g. "indiamart.com", or None

    class Config:
        from_attributes = True


class JobSummary(BaseModel):
    """
    Nested model containing a summary of lead stats once the job finishes.
    """
    total_leads: int = Field(..., description="Total leads found")
    top_score: float = Field(..., description="Highest relevance score among leads")
    high_confidence_count: int = Field(..., description="Count of leads classified with high confidence")


class JobDetailResponse(BaseModel):
    """
    Comprehensive details of a job, including dynamic progress and lead summary.
    """
    id: uuid.UUID
    url: str
    status: str
    progress: int
    progress_message: str
    total_pages_scraped: int
    created_at: datetime
    completed_at: Optional[datetime] = None
    error_message: Optional[str] = None
    summary: Optional[JobSummary] = None
    # Platform search mode fields
    input_mode: str = "direct"
    platform_key: Optional[str] = None
    platform_type: Optional[str] = None
    search_product: str = "SolidWorks"
    search_location: str = "Coimbatore, India"
    queries_used: List[str] = Field(default_factory=list)
    companies_harvested: int = 0
    companies_pre_filtered_out: int = 0

    class Config:
        from_attributes = True
        json_encoders = {
            datetime: lambda dt: dt.isoformat()
        }


class PlatformDetectResponse(BaseModel):
    """
    Lightweight response for the /detect-platform endpoint.
    """
    is_platform: bool
    platform_name: Optional[str] = None
    platform_type: str
    message: str
