"""
Protein API routes and endpoints.
"""

from fastapi import APIRouter, Query, HTTPException, status
from app.models.protein import ProteinStructureResponse
from app.services.protein_service import ProteinService
from fastapi import Response
import logging
logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/protein",
    tags=["protein"],
    responses={
        404: {"description": "Not found"},
        500: {"description": "Internal server error"}
    }
)

_protein_service = None


def get_protein_service() -> ProteinService:
    """Get the ProteinService singleton instance."""
    global _protein_service
    if _protein_service is None:
        _protein_service = ProteinService()
    return _protein_service


@router.get("", response_model=ProteinStructureResponse)
async def get_protein_data(protein_filename: str = Query(..., description="Protein filename to retrieve")):
    """
    Extract protein data from the given protein file name.
    Returns filtered protein information for 3D visualization.
    """
    try:
        service = get_protein_service()
        protein_data = await service.get_protein_structure(protein_filename)

        if not protein_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Protein file {protein_filename} not found"
            )

        return protein_data

    except Exception as e:
        logger.exception(
            f"Search fetch protein data for file_name :'{protein_filename}'")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to extract protein data: {str(e)}"
        )


@router.get("/raw")
async def get_raw_protein(
    protein_filename: str = Query(...,
                                  description="Protein filename to retrieve")
):
    """
    Get raw CIF file content from Google Cloud Storage.

    Args:
        filename: The protein file name (e.g., 'AF-O06917-F1-model_v4.cif')

    Returns:
        Raw CIF file content as plain text
    """
    try:
        service = get_protein_service()
        raw_content = await service.get_raw_protein_file(protein_filename)
        return Response(content=raw_content, media_type="text/plain")
    except Exception as e:
        logger.exception(
            f"Search fetch protein raw protein file :'{protein_filename}'")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to extract protein data: {str(e)}"
        )
