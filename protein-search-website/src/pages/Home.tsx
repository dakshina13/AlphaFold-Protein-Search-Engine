import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import "./Home.css";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const Home: React.FC = () => {
  const navigate = useNavigate();
  const [sequenceQuery, setSequenceQuery] = useState("");
  const [metadataQuery, setMetadataQuery] = useState("");

  const MIN_PROTEIN_LENGTH = 15;
  const MAX_PROTEIN_LENGTH = 2650;

  const [minLength, setMinLength] = useState(MIN_PROTEIN_LENGTH);
  const [maxLength, setMaxLength] = useState(MAX_PROTEIN_LENGTH);
  const [limit, setLimit] = useState(10);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleRankedSearch = async () => {
    if (!sequenceQuery.trim()) {
      setError("Please enter a sequence to search");
      return;
    }

    // Count only alphabetic characters
    const alphabeticCount = sequenceQuery.replace(/[^a-zA-Z]/g, "").length;
    if (alphabeticCount < 5) {
      setError(
        "Ranked search requires at least 5 alphabetic characters in the sequence",
      );
      return;
    }
    handleSearch(true);
  };

  const handleNormalSearch = async () => {
    if (!sequenceQuery.trim()) {
      setError("Please enter a sequence to search");
      return;
    }
    handleSearch(false);
  };

  const handleSearch = async (doRankedSearch: boolean) => {
    setIsLoading(true);
    setError(null);

    try {
      // Build API query parameters
      const apiParams = new URLSearchParams();

      apiParams.append("q", sequenceQuery);
      apiParams.append("species", metadataQuery);
      apiParams.append("limit", "10");
      apiParams.append("offset", "0");
      apiParams.append("min_len", minLength.toString());
      apiParams.append("max_len", maxLength.toString());
      apiParams.append("search_limit", limit.toString());
      apiParams.append("do_ranked_search", doRankedSearch.toString()); // Use parameter
      console.log("isRankedSearch.toString(): ", doRankedSearch.toString());

      // Call backend API
      const response = await fetch(
        `${API_BASE_URL}/api/v1/search?${apiParams.toString()}`,
        {
          method: "GET",
          headers: {
            accept: "application/json",
          },
        },
      );

      if (!response.ok) {
        throw new Error(`Search failed: ${response.statusText}`);
      }

      const results = await response.json();

      // Navigate to search results page with the results
      navigate("/search", {
        state: {
          results,
          query: sequenceQuery,
          metadata: metadataQuery,
          searchParams: {
            minLength,
            maxLength,
            isRankedSearch: doRankedSearch,
            limit,
          },
        },
      });
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "An error occurred during search",
      );
      console.error("Search error:", err);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="home-page">
      <header className="home-header">
        <div className="header-content">
          <h1>Protein Search</h1>
          <p className="subtitle">
            Search and explore protein structures from AlphaFold database
          </p>
        </div>
      </header>

      <div className="home-content">
        <div className="search-container">
          <div className="search-section">
            <h2>Search Parameters</h2>

            <div className="input-group">
              <label htmlFor="sequence-search" className="input-label">
                Sequence Search *
              </label>
              <p className="input-description">
                Enter amino acid sequence or pattern to search within protein
                sequences <span className="mandatory">(Mandatory Field)</span>
                <span className="tooltip">
                  <span
                    className="tooltip-icon"
                    aria-label="Wildcard syntax help"
                    tabIndex={0}
                  >
                    ?
                  </span>
                  <span className="tooltip-content" role="tooltip">
                    <strong>Wildcard / query language</strong>
                    <ul className="hint-list">
                      <li>20 amino acid case insensitive letters.</li>
                      <li><b><code>ACDEFGHIKLMNPQRSTVWY</code></b></li>
                      <li>
                        Wildcard: <b><code>.</code></b> (single amino acid)
                      </li>
                      <li>
                        Wildcard: <b><code>*</code></b> (zero or more amino acids)
                      </li>
                      <li>
                        Boolean operator: <b><code>&amp;</code></b> (AND)
                      </li>
                      <li>
                        Boolean operator: <b><code>|</code></b> (OR)
                      </li>
                      <li>
                        Boolean operator: <b><code>~</code></b> (NOT AND)
                      </li>
                      <li>
                        Anchors: <b><code>^</code></b> (START)
                      </li>
                      <li>
                        Anchors: <b><code>$</code></b> (END)
                      </li>
                      <li>Parentheses <b><code>()</code></b> for grouping.</li>
                    </ul>
                  </span>
                </span>
              </p>
              <textarea
                id="sequence-search"
                className="search-input sequence-textarea"
                placeholder="e.g., MKFLKFSLLTAVLLSVVFAFSSCGDDDD"
                value={sequenceQuery}
                onChange={(e) => setSequenceQuery(e.target.value)}
                rows={1}
                style={{
                  minHeight: "42px",
                  maxHeight: "300px",
                  overflow: "hidden",
                  resize: "none",
                }}
                onInput={(e) => {
                  const target = e.target as HTMLTextAreaElement;
                  target.style.height = "auto";
                  const newHeight = Math.min(target.scrollHeight, 300);
                  target.style.height = `${newHeight}px`;

                  // Show scrollbar only when content exceeds max height
                  if (target.scrollHeight > 300) {
                    target.style.overflow = "auto";
                  } else {
                    target.style.overflow = "hidden";
                  }
                }}
              />
            </div>

            <div className="input-group-row">
              <div className="input-group">
                <label htmlFor="metadata-search" className="input-label">
                  Metadata Search
                </label>
                <p className="input-description">
                  Search by organism name or Taxonomy ID
                </p>
                <input
                  id="metadata-search"
                  type="text"
                  className="search-input"
                  placeholder="e.g., Homo sapiens, 209154"
                  value={metadataQuery}
                  onChange={(e) => setMetadataQuery(e.target.value)}
                />
              </div>
              <div className="input-group">
                <label htmlFor="limit-select" className="input-label">
                  Results Limit
                </label>
                <p className="input-description">
                  Maximum number of results to return
                </p>
                <select
                  id="limit-select"
                  className="search-input limit-select"
                  value={limit}
                  onChange={(e) => setLimit(parseInt(e.target.value))}
                >
                  <option value={10}>10 results</option>
                  <option value={20}>20 results</option>
                  <option value={50}>50 results</option>
                  <option value={100}>100 results</option>
                  <option value={1000}>1000 results</option>
                </select>
              </div>
            </div>

            <div className="input-group">
              <label className="input-label">Protein Length Filter</label>
              <p className="input-description">
                Filter proteins by sequence length (number of amino acid
                residues)
              </p>
              <div className="slider-container">
                <div className="slider-values">
                  <span className="slider-value">
                    Min: <strong>{minLength}</strong> Amino Acids
                  </span>
                  <span className="slider-value">
                    Max: <strong>{maxLength}</strong> Amino Acids
                  </span>
                </div>
                <div className="slider-wrapper">
                  <div className="slider-track">
                    <div
                      className="slider-range"
                      style={{
                        left: `${(minLength / MAX_PROTEIN_LENGTH) * 100}%`,
                        width: `${((maxLength - minLength) / MAX_PROTEIN_LENGTH) * 100}%`,
                      }}
                    />
                  </div>
                  <input
                    type="range"
                    min={MIN_PROTEIN_LENGTH}
                    max={MAX_PROTEIN_LENGTH}
                    value={minLength}
                    onChange={(e) => {
                      const val = parseInt(e.target.value);
                      setMinLength(Math.min(val, maxLength));
                    }}
                    className="range-slider"
                    style={{ zIndex: minLength > maxLength - 100 ? 5 : 3 }}
                  />
                  <input
                    type="range"
                    min={MIN_PROTEIN_LENGTH}
                    max={MAX_PROTEIN_LENGTH}
                    value={maxLength}
                    onChange={(e) => {
                      const val = parseInt(e.target.value);
                      setMaxLength(Math.max(val, minLength));
                    }}
                    className="range-slider"
                    style={{ zIndex: 4 }}
                  />
                </div>
              </div>
            </div>

            {!isLoading && (
              <div className="button-group">
                <button
                  className="search-button"
                  onClick={handleNormalSearch}
                  disabled={isLoading}
                >
                  Normal Search
                </button>
                <button
                  className="search-button"
                  onClick={handleRankedSearch}
                  disabled={isLoading}
                >
                  Ranked Search
                </button>
              </div>
            )}
            {isLoading && (
              <div className="button-group">
                <p className="input-label">Searching...</p>
              </div>
            )}
            {error && <div className="error-message">{error}</div>}
          </div>
        </div>
      </div>
    </div>
  );
};

export default Home;
