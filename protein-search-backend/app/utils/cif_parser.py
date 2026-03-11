"""
CIF (Crystallographic Information File) parser for protein structure data.
Extracts metadata, secondary structure, and atom information from AlphaFold CIF files.
"""

from typing import Dict, List, Optional, Tuple
import re
import logging
logger = logging.getLogger(__name__)


class CIFParser:
    """Parser for CIF format protein structure files."""
    
    def __init__(self, cif_content: str):
        """
        Initialize parser with CIF file content.
        
        Args:
            cif_content: Raw CIF file content as string
        """
        self.content = cif_content
        self.blocks = self._split_into_blocks()
    
    def _split_into_blocks(self) -> Dict[str, str]:
        """Split CIF content into data blocks."""
        blocks = {}
        current_block = None
        current_content = []
        
        for line in self.content.split('\n'):
            if line.startswith('data_'):
                if current_block:
                    blocks[current_block] = '\n'.join(current_content)
                current_block = line[5:].strip()
                current_content = []
            elif current_block:
                current_content.append(line)
        
        if current_block:
            blocks[current_block] = '\n'.join(current_content)
        
        return blocks
    
    def _extract_loop_data(self, block: str, loop_name: str) -> List[Dict[str, str]]:
        """
        Extract data from a CIF loop structure.
        
        Args:
            block: CIF data block content
            loop_name: Name of the loop to extract
            
        Returns:
            List of dictionaries with loop data
        """
        lines = block.split('\n')
        in_loop = False
        headers = []
        data_rows = []
        
        for line in lines:
            line = line.strip()
            
            if line.startswith('loop_'):
                in_loop = True
                headers = []
                continue
            
            if in_loop:
                if line.startswith('_'):
                    # Extract header name
                    header = line.split()[0][1:]  # Remove leading underscore
                    headers.append(header)
                elif line and not line.startswith('#'):
                    # Check if we've hit a new section
                    if line.startswith('_') and '.' in line.split()[0]:
                        # This is a new single-value field, not loop data
                        in_loop = False
                        continue
                    
                    # Parse data row
                    parts = line.split()
                    if len(parts) >= len(headers):
                        row_dict = {headers[i]: parts[i] for i in range(len(headers))}
                        data_rows.append(row_dict)
                elif not line:
                    in_loop = False
        
        return data_rows
    
    def _extract_single_value(self, block: str, field_name: str) -> Optional[str]:
        """
        Extract a single value field from CIF block.
        
        Args:
            block: CIF data block content
            field_name: Field name to extract (without leading underscore)
            
        Returns:
            Field value or None
        """
        pattern = rf'^_{re.escape(field_name)}\s+(.+)$'
        
        for line in block.split('\n'):
            match = re.match(pattern, line.strip())
            if match:
                value = match.group(1).strip()
                # Remove quotes if present
                if value.startswith('"') and value.endswith('"'):
                    value = value[1:-1]
                elif value.startswith("'") and value.endswith("'"):
                    value = value[1:-1]
                return value if value != '?' else None
        
        return None

    def extract_metadata(self) -> Dict[str, any]:
        """
        Extract protein metadata from CIF file.
        
        Returns:
            Dictionary with metadata fields
        """
        # Get the main data block (usually the first one)
        main_block_name = list(self.blocks.keys())[0] if self.blocks else None
        if not main_block_name:
            return {}
        
        block = self.blocks[main_block_name]
        
        # Extract basic information
        metadata = {
            'id': main_block_name,
            'name': self._extract_single_value(block, 'entity.pdbx_description'),
            'description': self._extract_single_value(block, 'entity.pdbx_description'),
            'organism': self._extract_single_value(block, 'ma_target_ref_db_details.organism_scientific'),
            'method': 'AlphaFold prediction',  # This is AlphaFold data
            'gene_name': self._extract_single_value(block, 'ma_target_ref_db_details.gene_name'),
            'uniprot_accession': self._extract_single_value(block, 'ma_target_ref_db_details.db_accession'),
            'ncbi_taxonomy_id': self._extract_single_value(block, 'ma_target_ref_db_details.ncbi_taxonomy_id'),
        }
        
        # Extract sequence - it can be on the same line, next line, or span multiple lines with semicolons
        lines = block.split('\n')
        for i, line in enumerate(lines):
            if line.strip().startswith('_struct_ref.pdbx_seq_one_letter_code'):
                # Check if sequence is on the same line
                parts = line.strip().split(None, 1)  # Split on first whitespace
                if len(parts) > 1:
                    # Value is on the same line
                    value = parts[1].strip()
                    if value and value != '?':
                        metadata['sequence'] = value
                        logger.info(f"Extracted sequence: {value[:50]}... (total length: {len(value)})")
                elif i + 1 < len(lines):
                    # Check the next line
                    next_line = lines[i + 1].strip()
                    if next_line.startswith(';'):
                        # Multi-line sequence format with semicolons
                        sequence_lines = []
                        j = i + 1
                        while j < len(lines):
                            current_line = lines[j].strip()
                            # Check if it's the ending semicolon
                            if current_line == ';':
                                break
                            # Remove leading semicolon from first line and collect content
                            if current_line:
                                sequence_lines.append(current_line.lstrip(';'))
                            j += 1
                        
                        if sequence_lines:
                            # Join all lines without any separators
                            sequence = ''.join(sequence_lines)
                            metadata['sequence'] = sequence
                            logger.info(f"Extracted sequence: {sequence[:50]}... (total length: {len(sequence)})")
                    else:
                        # Single value on next line
                        if next_line and next_line != '?':
                            metadata['sequence'] = next_line
                            logger.info(f"Extracted sequence: {next_line[:50]}... (total length: {len(next_line)})")
                break
        
        # Extract sequence length from struct_ref.pdbx_align_end
        sequence_length = self._extract_single_value(block, 'struct_ref.pdbx_align_end')
        if sequence_length:
            try:
                metadata['sequence_length'] = int(sequence_length)
            except ValueError:
                if 'sequence' in metadata and metadata['sequence']:
                    metadata['sequence_length'] = len(metadata['sequence'])
                else:
                    metadata['sequence_length'] = None
        elif 'sequence' in metadata and metadata['sequence']:
            metadata['sequence_length'] = len(metadata['sequence'])
        
        # Extract model confidence (pLDDT score)
        plddt = self._extract_single_value(block, 'ma_qa_metric_global.metric_value')
        if plddt:
            try:
                metadata['model_confidence'] = float(plddt)
            except ValueError:
                metadata['model_confidence'] = None
        
        return metadata
    
    def extract_secondary_structures(self) -> List[Dict[str, any]]:
        """
        Extract secondary structure information from CIF file.
        
        Returns:
            List of secondary structure elements
        """
        main_block_name = list(self.blocks.keys())[0] if self.blocks else None
        if not main_block_name:
            return []
        
        block = self.blocks[main_block_name]
        
        # Extract secondary structure data from struct_conf loop
        struct_conf_data = self._extract_loop_data(block, 'struct_conf')
        
        secondary_structures = []
        for entry in struct_conf_data:
            # Map CIF structure types to common types
            conf_type = entry.get('struct_conf.conf_type_id', '')
            
            # Convert CIF type to readable format
            structure_type = self._map_structure_type(conf_type)
            
            if structure_type:
                secondary_structures.append({
                    'type': structure_type,
                    'start': int(entry.get('struct_conf.beg_label_seq_id', 0)),
                    'end': int(entry.get('struct_conf.end_label_seq_id', 0)),
                    'chain': entry.get('struct_conf.beg_label_asym_id', 'A')
                })
        
        return secondary_structures
    
    def _map_structure_type(self, cif_type: str) -> str:
        """
        Map CIF structure type codes to readable names.
        
        Args:
            cif_type: CIF structure type code
            
        Returns:
            Readable structure type name
        """
        type_mapping = {
            'HELX_RH_AL_P': 'helix',
            'HELX_RH_3T_P': 'helix',
            'STRN': 'strand',
            'TURN_TY1_P': 'turn',
            'BEND': 'bend'
        }
        return type_mapping.get(cif_type, cif_type.lower())

    def extract_atoms(self) -> List[Dict[str, any]]:
        """
        Extract atom coordinate data from CIF file.
        
        Returns:
            List of atom records
        """
        main_block_name = list(self.blocks.keys())[0] if self.blocks else None
        if not main_block_name:
            return []
        
        block = self.blocks[main_block_name]
        
        # Find the atom_site loop section
        lines = block.split('\n')
        in_atom_loop = False
        headers = []
        atoms = []
        
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            
            # Detect start of atom_site loop
            if line == 'loop_':
                # Check if next lines are atom_site headers
                j = i + 1
                temp_headers = []
                while j < len(lines) and lines[j].strip().startswith('_atom_site.'):
                    header_name = lines[j].strip().replace('_atom_site.', '')
                    temp_headers.append(header_name)
                    j += 1
                
                if temp_headers:
                    headers = temp_headers
                    in_atom_loop = True
                    i = j - 1  # Move to the line before data starts
            
            elif in_atom_loop and headers and line and not line.startswith('_') and not line.startswith('#') and not line.startswith('loop_'):
                # Parse atom data line
                parts = line.split()
                
                # Check if we've moved to a new loop or section
                if len(parts) == 0 or (len(parts) > 0 and parts[0].startswith('_')):
                    in_atom_loop = False
                    headers = []
                    i += 1
                    continue
                
                # Must have at least as many parts as headers
                if len(parts) >= len(headers):
                    try:
                        # Create header-to-index mapping
                        header_map = {header: idx for idx, header in enumerate(headers)}
                        
                        # Extract atom data using header mapping
                        atom_dict = {
                            'id': int(parts[header_map.get('id', 0)]),
                            'symbol': parts[header_map.get('type_symbol', 1)],
                            'name': parts[header_map.get('label_atom_id', 2)],
                            'residue': parts[header_map.get('label_comp_id', 5)],
                            'residue_id': int(parts[header_map.get('label_seq_id', 8)]),
                            'chain': parts[header_map.get('label_asym_id', 6)],
                            'x': float(parts[header_map.get('Cartn_x', 10)]),
                            'y': float(parts[header_map.get('Cartn_y', 11)]),
                            'z': float(parts[header_map.get('Cartn_z', 12)]),
                            'b_factor': float(parts[header_map.get('B_iso_or_equiv', 14)])
                        }
                        atoms.append(atom_dict)
                    except (ValueError, KeyError, IndexError):
                        # Skip malformed lines
                        pass
            
            i += 1
        
        return atoms
    
    def extract_quality_scores(self) -> Optional[Dict[str, any]]:
        """
        Extract per-residue quality scores (pLDDT).
        
        Returns:
            Dictionary with quality score information
        """
        main_block_name = list(self.blocks.keys())[0] if self.blocks else None
        if not main_block_name:
            return None
        
        block = self.blocks[main_block_name]
        
        # Extract per-residue pLDDT scores
        qa_local_data = self._extract_loop_data(block, 'ma_qa_metric_local')
        
        if not qa_local_data:
            return None
        
        scores = {}
        for entry in qa_local_data:
            try:
                residue_id = int(entry.get('ma_qa_metric_local.label_seq_id', 0))
                score = float(entry.get('ma_qa_metric_local.metric_value', 0.0))
                scores[residue_id] = score
            except (ValueError, KeyError):
                continue
        
        return {
            'description': 'Per-residue quality scores (pLDDT)',
            'scores': scores
        } if scores else None
    
    def parse_all(self) -> Dict[str, any]:
        """
        Parse all relevant data from CIF file.
        
        Returns:
            Dictionary containing all parsed data
        """
        return {
            'metadata': self.extract_metadata(),
            'atoms': self.extract_atoms(),
            'secondary_structures': self.extract_secondary_structures(),
            'quality_scores': self.extract_quality_scores()
        }