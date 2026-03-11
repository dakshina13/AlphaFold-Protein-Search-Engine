"""
Protein structure service for fetching and parsing protein data from Google Cloud Storage.
"""

from google.cloud import storage
from google.oauth2 import service_account
from fastapi import HTTPException
import os
from typing import List
from app.utils.cif_parser import CIFParser
from app.models.protein import ProteinStructureResponse, ProteinMetadata, SecondaryStructure, Atom
import logging
logger = logging.getLogger(__name__)

class ProteinService:
    """Service for handling protein structure data from GCS."""
    
    def __init__(self):
        """Initialize the protein service with GCS credentials."""
        # Load service account credentials
        credentials_path = os.getenv('GOOGLE_APPLICATION_CREDENTIALS', 'path/to/service-account-key.json')
        
        if not os.path.exists(credentials_path):
            raise RuntimeError(f"Service account credentials not found at: {credentials_path}")
        
        credentials = service_account.Credentials.from_service_account_file(credentials_path)
        self.storage_client = storage.Client(credentials=credentials)
        self.bucket_name = 'public-datasets-deepmind-alphafold-v4'
    
    async def get_protein_structure(self, protein_file_name: str) -> ProteinStructureResponse:
        """
        Fetch and parse protein structure from GCS.
        
        Args:
            protein_file_name: AF-{UNIPROT_ID}-F1-model_v4.cif 
                                UniProt accession ID (e.g., 'O06917')
            
        Returns:
            ProteinStructureResponse with parsed structure data
            
        Raises:
            HTTPException: If protein not found or parsing fails
        """
        try:  
            # Get the bucket
            bucket = self.storage_client.bucket(self.bucket_name)
            blob = bucket.blob(protein_file_name)
            
            # Check if file exists
            if not blob.exists():
                raise HTTPException(
                    status_code=404,
                    detail=f"Protein structure not found for ID: {protein_file_name}"
                )
            # logger.info(blob.exists())
            
            # Download the CIF file content
            cif_content = blob.download_as_text()
            
            # Parse the CIF file
            parser = CIFParser(cif_content)
            parsed_data = parser.parse_all()
            
            # Convert to response models
            metadata = ProteinMetadata(**parsed_data['metadata'])
            
            # Convert atoms
            atoms = [Atom(**atom_data) for atom_data in parsed_data['atoms']]
            
            # Convert secondary structures
            secondary_structures = [
                SecondaryStructure(**ss_data) 
                for ss_data in parsed_data['secondary_structures']
            ]
            
            logger.info(f"Number of atoms parsed: {len(parsed_data['atoms'])}")
            pdb_data = atoms_to_pdb(atoms)

            # Build response
            response = ProteinStructureResponse(
                metadata=metadata,
                atoms=atoms,
                secondary_structures=secondary_structures,
                quality_scores=parsed_data.get('quality_scores'),
                pdb_data=pdb_data
            )
            
            return response
            
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to fetch or parse protein structure: {str(e)}"
            )
        
    async def get_raw_protein_file(self, protein_file_name: str) -> str:
        """
        Fetch raw CIF file content from GCS.
        
        Args:
            protein_file_name: AF-{UNIPROT_ID}-F1-model_v4.cif 
                                UniProt accession ID (e.g., 'O06917')
            
        Returns:
            Raw CIF file content as string
            
        Raises:
            HTTPException: If protein file not found
        """
        try:  
            # Get the bucket
            bucket = self.storage_client.bucket(self.bucket_name)
            blob = bucket.blob(protein_file_name)
            
            # Check if file exists
            if not blob.exists():
                raise HTTPException(
                    status_code=404,
                    detail=f"Protein file not found: {protein_file_name}"
                )
            
            # Download and return the raw CIF file content
            cif_content = blob.download_as_text()
            return cif_content
            
        except HTTPException:
            raise
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Failed to fetch protein file: {str(e)}"
            )

def atoms_to_pdb(atoms: List[Atom]) -> str:
    """
    Convert list of Atom objects to PDB format string.
    Ensures proper formatting for 3Dmol.js visualization.
    """
    if not atoms:
        return ""
    
    pdb_lines = []
    current_chain = None
    
    # Sort atoms by chain, residue_id, and then by atom name to ensure proper order
    sorted_atoms = sorted(atoms, key=lambda a: (a.chain or '', a.residue_id or 0, a.name or ''))
    
    for atom in sorted_atoms:
        # Add TER record when chain changes
        if current_chain is not None and atom.chain != current_chain:
            pdb_lines.append("TER")
        current_chain = atom.chain
        
        # PDB format:
        # ATOM      1  N   MET A   1      38.075  -2.907 -42.235  1.00 60.20           N
        # Columns:  1-6   7-11 13-16 17-20 22 23-26    31-38   39-46   47-54 55-60 61-66        77-78
        
        # Format each field
        record_name = "ATOM  "  # Columns 1-6
        serial = f"{atom.id:5d}"  # Columns 7-11 (right-aligned)
        
        # Atom name formatting (columns 13-16)
        # If name is 1-3 chars, left-align with leading space
        # If name is 4 chars, no leading space
        if len(atom.name) < 4:
            atom_name = f" {atom.name:<3}"
        else:
            atom_name = atom.name[:4]
        
        alt_loc = " "  # Column 17
        res_name = f"{atom.residue:>3}"  # Columns 18-20 (right-aligned)
        chain_id = f" {atom.chain}" if atom.chain else "  "  # Columns 21-22
        res_seq = f"{atom.residue_id:4d}"  # Columns 23-26 (right-aligned)
        icode = " "  # Column 27
        spaces1 = "   "  # Columns 28-30
        
        # Coordinates (8.3f format)
        x = f"{atom.x:8.3f}"  # Columns 31-38
        y = f"{atom.y:8.3f}"  # Columns 39-46
        z = f"{atom.z:8.3f}"  # Columns 47-54
        
        occupancy = "  1.00"  # Columns 55-60
        temp_factor = f"{atom.b_factor:6.2f}" if atom.b_factor is not None else "  0.00"  # Columns 61-66
        
        spaces2 = "          "  # Columns 67-76
        element = f"{atom.symbol:>2}" if atom.symbol else "  "  # Columns 77-78
        
        # Construct the line
        line = (
            f"{record_name}{serial} {atom_name}{alt_loc}{res_name}{chain_id}"
            f"{res_seq}{icode}{spaces1}{x}{y}{z}{occupancy}{temp_factor}"
            f"{spaces2}{element}"
        )
        
        pdb_lines.append(line)
    
    # Add final TER and END
    pdb_lines.append("TER")
    pdb_lines.append("END")
    
    return "\n".join(pdb_lines)