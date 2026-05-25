from uuid import UUID
from fastapi import HTTPException, status


class JobNotFoundException(HTTPException):
    """
    Exception raised when a requested ScrapeJob does not exist in the database.
    """
    def __init__(self, job_id: UUID):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Scrape job with ID {job_id} not found."
        )


class LeadNotFoundException(HTTPException):
    """
    Exception raised when a requested Lead does not exist in the database.
    """
    def __init__(self, lead_id: UUID):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Lead with ID {lead_id} not found."
        )


class InvalidURLException(HTTPException):
    """
    Exception raised when a submitted target URL is invalid or unreachable.
    """
    def __init__(self, url: str, reason: str):
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Submitted URL '{url}' is invalid or unreachable. Reason: {reason}"
        )
