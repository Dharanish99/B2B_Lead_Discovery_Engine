import logging
from uuid import UUID
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.lead import Lead
from app.schemas.lead import LeadResponse
from app.core.exceptions import LeadNotFoundException

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/{lead_id}", response_model=LeadResponse)
async def get_lead(lead_id: UUID, db: AsyncSession = Depends(get_db)):
    """
    Retrieve full profile details for a single discovered B2B lead.
    Raises LeadNotFoundException if no record exists for the given ID.
    """
    result = await db.execute(select(Lead).where(Lead.id == lead_id))
    lead = result.scalar_one_or_none()

    if not lead:
        raise LeadNotFoundException(lead_id)

    return LeadResponse.model_validate(lead)
