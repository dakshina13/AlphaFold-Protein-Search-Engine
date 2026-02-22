from pydantic import BaseModel, Field
from typing import List, Optional, Dict

class Atom(BaseModel):
    """Atom coordinate data"""
    id: Optional[int] = None
    symbol: Optional[str] = None
    name: Optional[str] = None
    residue: Optional[str] = None
    residue_id: Optional[int] = None
    chain: str
    x: float
    y: float
    z: float
    b_factor: Optional[float] = Field(None, description="Temperature factor or pLDDT score")

class QualityScores(BaseModel):
    """Per-residue quality scores"""
    description: Optional[str] = None
    scores: Optional[Dict[int, float]] = None

class ProteinMetadata(BaseModel):
    """Protein metadata extracted from CIF"""
    id: str
    name: str
    description: str
    organism: str
    sequence: Optional[str] = None
    sequence_length: Optional[int] = None
    method: str
    model_confidence: Optional[float] = None
    gene_name: Optional[str] = None
    uniprot_accession: Optional[str] = None
    ncbi_taxonomy_id: Optional[str] = None
    
class SecondaryStructure(BaseModel):
    """Secondary structure information"""
    type: str
    start: int
    end: int
    chain: str

class ProteinStructureResponse(BaseModel):
    """Complete protein structure response"""
    metadata: ProteinMetadata
    atoms: List[Atom]
    secondary_structures: List[SecondaryStructure]
    quality_scores: Optional[QualityScores] = None
    pdb_data: Optional[str] = Field(None, description="PDB format string for 3Dmol.js")