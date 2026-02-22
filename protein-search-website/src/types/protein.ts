export interface Atom {
  id: number;
  symbol: string;
  name: string;
  residue: string;
  residue_id: number;
  chain: string;
  x: number;
  y: number;
  z: number;
  b_factor: number;
}

export interface ProteinMetadata {
  id: string;
  name: string;
  description: string;
  organism: string;
  sequence: string;
  sequence_length: number;
  method: string;
  model_confidence: number | null;
  gene_name: string | null;
  uniprot_accession: string | null;
  ncbi_taxonomy_id: string | null;
}

export interface SecondaryStructure {
  type: 'helix' | 'strand' | 'turn' | string;
  start: number;
  end: number;
  chain: string;
}

export interface ProteinStructureResponse {
  metadata: ProteinMetadata;
  atoms: Atom[];
  secondary_structures: SecondaryStructure[];
  quality_scores: Record<number, number> | null;
  pdb_data?: string; // Add this field;
}