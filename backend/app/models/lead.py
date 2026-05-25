import uuid
from datetime import datetime, timezone
from typing import Optional, Any
from sqlalchemy import String, Float, Boolean, DateTime, ForeignKey, Uuid, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class Lead(Base):
    """
    ORM representation of a discovered business lead.
    """
    __tablename__ = "leads"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True
    )
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("jobs.id", ondelete="CASCADE"),
        nullable=False
    )
    company_name: Mapped[str] = mapped_column(String, nullable=False)
    url: Mapped[str] = mapped_column(String, nullable=False)
    domain: Mapped[str] = mapped_column(String, nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    confidence: Mapped[str] = mapped_column(String, nullable=False)  # "high", "medium", "low"
    sector: Mapped[str] = mapped_column(String, nullable=False)
    reasoning: Mapped[str] = mapped_column(String, nullable=False)
    evidence: Mapped[Any] = mapped_column(JSON, default=list, nullable=False)  # list of exact quote strings
    direct_cad_mention: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    cad_tools_found: Mapped[Any] = mapped_column(JSON, default=list, nullable=False)  # list of strings
    job_roles_found: Mapped[Any] = mapped_column(JSON, default=list, nullable=False)  # list of strings
    keyword_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    contact_phone: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    contact_email: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    contact_address: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    pages_scraped: Mapped[Any] = mapped_column(JSON, default=list, nullable=False)  # list of URLs scraped for this lead
    # Which platform this lead was harvested from, e.g. "indiamart.com", "tradeindia.com", "direct"
    source_platform: Mapped[str] = mapped_column(String, default="direct", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )

    # Relationships
    job: Mapped["ScrapeJob"] = relationship("ScrapeJob", back_populates="leads")

    def __repr__(self) -> str:
        return (
            f"<Lead(id={self.id}, company_name='{self.company_name}', domain='{self.domain}', "
            f"score={self.score}, confidence='{self.confidence}', source='{self.source_platform}')>"
        )
