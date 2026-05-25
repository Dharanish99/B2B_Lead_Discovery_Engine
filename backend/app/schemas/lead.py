import uuid
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field


class LeadResponse(BaseModel):
    """
    Schema for full lead representation.
    """
    id: uuid.UUID
    job_id: uuid.UUID
    company_name: str
    url: str
    domain: str
    score: float
    confidence: str
    sector: str
    reasoning: str
    evidence: List[str] = Field(default_factory=list)
    direct_cad_mention: bool
    cad_tools_found: List[str] = Field(default_factory=list)
    job_roles_found: List[str] = Field(default_factory=list)
    keyword_score: float
    contact_phone: Optional[str] = None
    contact_email: Optional[str] = None
    contact_address: Optional[str] = None
    pages_scraped: List[str] = Field(default_factory=list)
    # Which platform this lead was originally harvested from
    source_platform: str = "direct"
    created_at: datetime

    class Config:
        from_attributes = True
        json_encoders = {
            datetime: lambda dt: dt.isoformat()
        }
