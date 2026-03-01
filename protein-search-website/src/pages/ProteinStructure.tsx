import React, { useState, useEffect } from "react";
import { useParams, useNavigate, useSearchParams } from "react-router-dom";
import ProteinViewer from "../components/ProteinViewer";
import type { ProteinStructureResponse } from "../types/protein";
import "./ProteinStructure.css";
import ProteinSequence from "../components/ProteinSequence";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const ProteinStructure: React.FC = () => {
  const { filename } = useParams<{ filename: string }>();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();

  // Get the query parameter
  const searchQuery = searchParams.get("query") || "";

  const [proteinData, setProteinData] =
    useState<ProteinStructureResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string>("");
  const [viewStyle, setViewStyle] = useState<
    "cartoon" | "stick" | "sphere" | "line"
  >("cartoon");
  const [colorScheme, setColorScheme] = useState<"spectrum" | "bfactor">(
    "spectrum",
  );

  // Add description mappings
  const styleDescriptions = {
    cartoon:
      "Shows protein backbone as ribbons and tubes, ideal for viewing secondary structures like helices and sheets.",
    stick:
      "Displays atoms as sticks connected by bonds, useful for examining detailed atomic interactions.",
    sphere:
      "Renders atoms as spheres (space-filling model), shows molecular volume and surface.",
    line: "Simple wireframe representation showing only bonds between atoms.",
  };

  const colorDescriptions = {
    spectrum:
      "Colors protein from N-terminus (blue) to C-terminus (red) in rainbow gradient.",
    chain: "Different colors for each polypeptide chain in the structure.",
    secondary:
      "Colors based on secondary structure: helices (purple), sheets (yellow), loops (gray).",
    bfactor:
      "Colors by confidence score (pLDDT): blue (high confidence) to red (low confidence).",
  };

  useEffect(() => {
    if (!filename) {
      setError("No filename provided");
      setLoading(false);
      return;
    }

    loadProteinData(filename);
  }, [filename]);

  const loadProteinData = async (protein_filename: string) => {
    setLoading(true);
    setError("");

    try {
      console.log(`Fetching protein data from backend: ${protein_filename}`);

      const response = await fetch(
        `${API_BASE_URL}/api/v1/protein?protein_filename=${protein_filename}`,
      );

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || `HTTP ${response.status}`);
      }

      const data: ProteinStructureResponse = await response.json();
      setProteinData(data);

      console.log(`Loaded ${data.atoms.length} atoms`);
      console.log(`Metadata:`, data.metadata);
    } catch (err) {
      console.error("Error loading protein data:", err);
      setError(
        err instanceof Error ? err.message : "Failed to load protein structure",
      );
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadCIF = async () => {
    if (!filename) return;

    try {
      const response = await fetch(
        `${API_BASE_URL}/api/v1/protein/raw?protein_filename=${filename}`,
      );

      if (!response.ok) {
        throw new Error(`Failed to download CIF file: ${response.status}`);
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename.endsWith(".cif") ? filename : `${filename}.cif`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    } catch (err) {
      console.error("Error downloading CIF:", err);
      alert("Failed to download CIF file. Please try again.");
    }
  };

  if (loading) {
    return (
      <div className="protein-structure-page">
        <div className="loading-container">
          <div className="spinner"></div>
          <p>Loading protein structure...</p>
          <p className="loading-subtext">
            Fetching {filename} from AlphaFold database...
          </p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="protein-structure-page">
        <div className="error-container">
          <h2>Error Loading Protein</h2>
          <p>{error}</p>
          <p className="error-hint">
            Make sure the protein ID is in the correct format:
            <code>AF-[UniProtID]-F1-model_v4</code>
          </p>
          <p className="error-example">
            Example: <code>AF-O06917-F1-model_v4</code>
          </p>
          <button onClick={() => navigate(-1)} className="back-button">
            ← Go Back
          </button>
        </div>
      </div>
    );
  }

  if (!proteinData) {
    return <div>No data available</div>;
  }

  // Add this check
  if (!proteinData.pdb_data) {
    return (
      <div className="protein-structure-page">
        <div className="error-container">
          <h2>Visualization Error</h2>
          <p>PDB data is not available for this protein structure.</p>
          <button onClick={() => navigate(-1)} className="back-button">
            ← Go Back
          </button>
        </div>
      </div>
    );
  }

  const { metadata, atoms, secondary_structures, quality_scores } = proteinData;

  // Calculate average quality score
  const avgQuality = quality_scores
    ? Object.values(quality_scores).reduce((a, b) => a + b, 0) /
      Object.values(quality_scores).length
    : metadata.model_confidence;

  return (
    <div className="protein-structure-page">
      <header className="protein-header">
        <div className="header-content">
          <button onClick={() => navigate(-1)} className="back-button">
            ← Back to Search
          </button>
          <h1>{metadata.name}</h1>
          <p className="protein-id">
            {metadata.uniprot_accession &&
              `UniProt: ${metadata.uniprot_accession} | `}
            AlphaFold ID: {metadata.id}
          </p>
          {metadata.gene_name && (
            <p className="gene-name">Gene: {metadata.gene_name}</p>
          )}
        </div>
      </header>
      <div className="protein-content">
        <aside className="protein-sidebar">
          <div className="metadata-section">
            <h2>Protein Information</h2>

            <div className="metadata-item">
              <span className="metadata-label">Name:</span>
              <span className="metadata-value">{metadata.name}</span>
            </div>

            <div className="metadata-item">
              <span className="metadata-label">Organism:</span>
              <span className="metadata-value">{metadata.organism}</span>
            </div>

            {metadata.gene_name && (
              <div className="metadata-item">
                <span className="metadata-label">Gene:</span>
                <span className="metadata-value">{metadata.gene_name}</span>
              </div>
            )}

            <div className="metadata-item">
              <span className="metadata-label">Length:</span>
              <span className="metadata-value">
                {metadata.sequence_length} residues
              </span>
            </div>

            <div className="metadata-item">
              <span className="metadata-label">Atoms:</span>
              <span className="metadata-value">
                {atoms.length.toLocaleString()}
              </span>
            </div>

            <div className="metadata-item">
              <span className="metadata-label">Method:</span>
              <span className="metadata-value">{metadata.method}</span>
            </div>

            {avgQuality && (
              <div className="metadata-item">
                <span className="metadata-label">Model Confidence:</span>
                <span className="metadata-value confidence-score">
                  {avgQuality.toFixed(2)}%
                  <div className="confidence-bar">
                    <div
                      className="confidence-fill"
                      style={{
                        width: `${avgQuality}%`,
                        backgroundColor:
                          avgQuality > 90
                            ? "#4caf50"
                            : avgQuality > 70
                              ? "#ff9800"
                              : "#f44336",
                      }}
                    />
                  </div>
                </span>
              </div>
            )}

            {secondary_structures.length > 0 && (
              <div className="metadata-item">
                <span className="metadata-label">Secondary Structures:</span>
                <span className="metadata-value">
                  {
                    secondary_structures.filter((s) => s.type === "helix")
                      .length
                  }{" "}
                  helices,{" "}
                  {
                    secondary_structures.filter((s) => s.type === "strand")
                      .length
                  }{" "}
                  strands
                </span>
              </div>
            )}
          </div>

          <div className="controls-section">
            <h3>Visualization Style</h3>
            <p className="control-description">
              {styleDescriptions[viewStyle]}
            </p>
            <select
              value={viewStyle}
              onChange={(e) => setViewStyle(e.target.value as any)}
              className="control-select"
            >
              <option value="cartoon">Cartoon (Ribbon)</option>
              <option value="stick">Stick</option>
              <option value="sphere">Sphere</option>
              <option value="line">Line</option>
            </select>

            <h3>Color Scheme</h3>
            <p className="control-description">
              {colorDescriptions[colorScheme]}
            </p>
            <select
              value={colorScheme}
              onChange={(e) => setColorScheme(e.target.value as any)}
              className="control-select"
            >
              <option value="spectrum">Spectrum (Rainbow)</option>
              <option value="bfactor">Confidence (pLDDT)</option>
            </select>

            <div className="download-buttons">
              <button onClick={handleDownloadCIF} className="download-button">
                📥 Download CIF
              </button>
            </div>
          </div>

          <div className="description-section">
            <h3>Description</h3>
            <p>{metadata.description}</p>
          </div>
        </aside>

        <main className="protein-viewer-container">
          <div className="sequence-section-main">
            <h2>Sequence (Total length: {metadata.sequence_length})</h2>
            {searchQuery && (
              <div className="sequence-search-info">
                <span className="search-info-label">Search query:</span>
                <code className="search-query-text">{searchQuery}</code>
                <span className="search-info-matches">
                  {(() => {
                    const upperSequence =
                      metadata.sequence?.toUpperCase() || "";
                    let totalMatches = 0;

                    // Split query by whitespace to get individual search terms
                    const searchTerms = searchQuery
                      .trim()
                      .split(/\s+/)
                      .filter((term) => term.length > 0);

                    searchTerms.forEach((term) => {
                      const startsWithCaret = term.startsWith("^");
                      const endsWithDollar = term.endsWith("$");

                      // Extract the actual search pattern (remove anchors)
                      let pattern = term;
                      if (startsWithCaret) pattern = pattern.substring(1);
                      if (endsWithDollar) pattern = pattern.slice(0, -1);

                      // Remove non-alphabetic characters from the pattern
                      pattern = pattern.replace(/[^A-Za-z]/g, "").toUpperCase();

                      if (pattern.length === 0) return;

                      // Handle different anchor combinations
                      if (startsWithCaret && endsWithDollar) {
                        // Must match entire sequence
                        if (upperSequence === pattern) {
                          totalMatches++;
                        }
                      } else if (startsWithCaret) {
                        // Must match at start
                        if (upperSequence.startsWith(pattern)) {
                          totalMatches++;
                        }
                      } else if (endsWithDollar) {
                        // Must match at end
                        if (upperSequence.endsWith(pattern)) {
                          totalMatches++;
                        }
                      } else {
                        // Regular search - count all occurrences
                        let pos = 0;
                        while (
                          (pos = upperSequence.indexOf(pattern, pos)) !== -1
                        ) {
                          totalMatches++;
                          pos++;
                        }
                      }
                    });

                    return totalMatches > 0
                      ? `(${totalMatches} match${totalMatches !== 1 ? "es" : ""} found)`
                      : "(no matches found)";
                  })()}
                </span>
              </div>
            )}
            <div className="sequence-display-main">
              {metadata.sequence ? (
                <ProteinSequence
                  sequence={metadata.sequence}
                  highlightQuery={searchQuery}
                />
              ) : (
                <p>Sequence not available</p>
              )}
            </div>
          </div>
          <ProteinViewer
            proteinData={proteinData}
            style={viewStyle}
            colorScheme={colorScheme}
            height="800px"
          />
        </main>
      </div>
    </div>
  );
};

export default ProteinStructure;
