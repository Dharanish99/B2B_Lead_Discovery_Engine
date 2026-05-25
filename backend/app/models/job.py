import uuid
from datetime import datetime, timezone
from typing import List, Optional, Any
from sqlalchemy import String, Integer, DateTime, Uuid, JSON
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.database import Base


class ScrapeJob(Base):
    """
    ORM representation of a lead scraping & discovery job.
    """
    __tablename__ = "jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True
    )
    url: Mapped[str] = mapped_column(String, nullable=False)
    status: Mapped[str] = mapped_column(
        String,
        default="pending",
        nullable=False
    )  # "pending" | "detecting" | "searching" | "harvesting" | "filtering"
       # | "scraping" | "extracting" | "scoring" | "done" | "failed"
    progress: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    progress_message: Mapped[str] = mapped_column(
        String,
        default="Job queued...",
        nullable=False
    )
    total_pages_scraped: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(timezone.utc),
        nullable=False
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(String, nullable=True)

    # --- Platform search mode fields ---
    # "direct" = single company URL was submitted; "platform_search" = a platform URL was submitted
    input_mode: Mapped[str] = mapped_column(String, default="direct", nullable=False)
    # e.g. "indiamart.com", "tradeindia.com", None for direct company URLs
    platform_key: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # "b2b_directory" | "forum" | "maps" | "startup_database" | "professional_network" | "company"
    platform_type: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    # The software product being targeted (default: SolidWorks)
    search_product: Mapped[str] = mapped_column(String, default="SolidWorks", nullable=False)
    # The geographic region to filter companies by
    search_location: Mapped[str] = mapped_column(String, default="Coimbatore, India", nullable=False)
    # LLM-generated search queries used during platform harvesting
    queries_used: Mapped[Any] = mapped_column(JSON, default=list, nullable=False)
    # Total companies discovered on the platform before pre-filtering
    companies_harvested: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Companies rejected by the fast pre-filter stage
    companies_pre_filtered_out: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Relationships
    leads: Mapped[List["Lead"]] = relationship(
        "Lead",
        back_populates="job",
        cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return (
            f"<ScrapeJob(id={self.id}, url='{self.url}', status='{self.status}', "
            f"mode='{self.input_mode}', progress={self.progress}%)>"
        )
