import React, { useState, useEffect } from "react";
import { useLocation, useSearchParams, useNavigate } from "react-router-dom";
import type { SearchResponse } from "../types";
import "./SearchResults.css";

const SearchResults: React.FC = () => {
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [results, setResults] = useState<SearchResponse | null>(
    location.state?.results || null,
  );
  const query = location.state?.query || searchParams.get("q") || "";
  const metadata =
    location.state?.metadata || searchParams.get("metadata") || "";
  const searchParamsState = location.state?.searchParams || {};

  const formatSearchTime = (timeString: string): string => {
    // Parse format "0:00:02.761130"
    const parts = timeString.split(":");
    if (parts.length !== 3) return timeString;

    const hours = parseInt(parts[0]);
    const minutes = parseInt(parts[1]);
    const seconds = parseFloat(parts[2]);

    if (hours > 0) {
      return `${hours}h ${minutes}m ${seconds.toFixed(2)}s`;
    } else if (minutes > 0) {
      return `${minutes}m ${seconds.toFixed(2)}s`;
    } else {
      return `${seconds.toFixed(2)}s`;
    }
  };

  // Update results when location state changes
  useEffect(() => {
    if (location.state?.results) {
      setResults(location.state.results);
    }
  }, [location.state]);

  const handleResultClick = (proteinName: string) => {
    navigate(
      `/protein/${proteinName}-model_v4.cif?query=${encodeURIComponent(query)}`,
    );
  };

  return (
    <div className="search-results-page">
      <header className="results-header">
        <div className="header-content">
          <button onClick={() => navigate("/")} className="back-button">
            ← New Search
          </button>
          <h1>Search Results</h1>
          <p className="results-subtitle">
            {results && results.results && results.results.length > 0
              ? `Found ${results.total || results.results.length} matching proteins`
              : "No results found"}
          </p>
        </div>
      </header>

      <div className="results-content">
        <div className="search-summary-box">
          <h2>Search Parameters</h2>

          {query && (
            <div className="summary-section">
              <label className="summary-label">Sequence Search</label>
              <p className="summary-description">
                Amino acid sequence or pattern searched
              </p>
              <code className="summary-value-code">{query}</code>
            </div>
          )}
          {results?.search_time && (
            <div className="summary-section">
              <label className="summary-label">Search Time</label>
              <p className="summary-description">
                Time taken to execute the search query
              </p>
              <div className="summary-value">{formatSearchTime(results.search_time)}</div>
            </div>
          )}

          {metadata && (
            <div className="summary-section">
              <label className="summary-label">Metadata Search</label>
              <p className="summary-description">Metadata searched</p>
              <code className="summary-value-code">{metadata}</code>
            </div>
          )}

          <div className="summary-section">
            <label className="summary-label">Search Mode</label>
            <p className="summary-description">
              {searchParamsState.isRankedSearch
                ? "Ranked search with relevance scoring"
                : "Standard sequence matching"}
            </p>
            <div className="summary-value">
              {searchParamsState.isRankedSearch
                ? "Ranked Search"
                : "Normal Search"}
            </div>
          </div>

          <div className="summary-section">
            <label className="summary-label">Protein Length Filter</label>
            <p className="summary-description">
              Filter by sequence length (amino acid residues)
            </p>
            <div className="summary-value">
              {searchParamsState.minLength || 15} -{" "}
              {searchParamsState.maxLength || 2650} amino acids
            </div>
          </div>

          <div className="summary-section">
            <label className="summary-label">Results Limit</label>
            <p className="summary-description">
              Maximum number of results to return
            </p>
            <div className="summary-value">
              {searchParamsState.limit || 10} results
            </div>
          </div>
          
        </div>
        {results && results.results && results.results.length > 0 ? (
          <div className="results-list">
            {results.results.map((result, index) => {
              const { prot_name, prot_desc, species, score } = result;
              return (
                <div
                  key={index}
                  className="result-item-box"
                  onClick={() => handleResultClick(prot_name)}
                >
                  <div className="result-content">
                    <div className="result-column">
                      <div className="result-row">
                        <span></span>
                        <span
                          className="result-label"
                          title="Unique identifier for the protein"
                        >
                          Protein ID:
                        </span>
                        <span className="result-value result-protein-id ">
                          {prot_name}
                        </span>
                      </div>
                      <div className="result-row">
                        <span></span>
                        <span
                          className="result-label"
                          title="Functional description of the protein"
                        >
                          Protein Description:
                        </span>
                        <span className="result-value">{prot_desc}</span>
                      </div>
                      <div className="result-row">
                        <span></span>
                        <span
                          className="result-label"
                          title="Scientific name of the organism"
                        >
                          Organism Name:
                        </span>
                        <span className="result-value organism-name">
                          {species}
                        </span>
                      </div>
                      {searchParamsState.isRankedSearch && (
                        <div className="result-row">
                          <span></span>
                          <span
                            className="result-label"
                            title="Relevance score for ranked search"
                          >
                            Score:
                          </span>
                          <span className="result-value result-score">
                            {score.toPrecision(4)}
                          </span>
                        </div>
                      )}
                    </div>
                  </div>
                  <div className="result-arrow">→</div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="no-results-box">
            <h3>No Results Found</h3>
            <p>Try adjusting your search parameters or query</p>
          </div>
        )}
      </div>
    </div>
  );
};

export default SearchResults;
