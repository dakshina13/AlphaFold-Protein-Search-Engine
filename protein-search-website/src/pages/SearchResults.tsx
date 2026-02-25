import React, { useState, useEffect } from "react";
import { useLocation, useSearchParams, useNavigate } from "react-router-dom";
import type { SearchResponse } from "../types";
import "./SearchResults.css";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

const SearchResults: React.FC = () => {
  const pageLimit = 10;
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
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Update results when location state changes
  useEffect(() => {
    if (location.state?.results) {
      setResults(location.state.results);
    }
  }, [location.state]);

  const fetchPage = async (offset: number) => {
    setIsLoading(true);
    setError(null);

    try {
      const apiParams = new URLSearchParams();
      apiParams.append("q", query);
      apiParams.append("species", metadata);
      apiParams.append("limit", pageLimit.toString());
      apiParams.append("offset", offset.toString());
      apiParams.append(
        "min_len",
        (searchParamsState.minLength || 15).toString(),
      );
      apiParams.append(
        "max_len",
        (searchParamsState.maxLength || 2650).toString(),
      );
      apiParams.append(
        "search_limit",
        (searchParamsState.limit || 10).toString(),
      );
      apiParams.append(
        "do_ranked_search",
        (searchParamsState.isRankedSearch || false).toString(),
      );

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

      const newResults = await response.json();
      setResults(newResults);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "An error occurred while fetching results",
      );
      console.error("Pagination error:", err);
    } finally {
      setIsLoading(false);
    }
  };

  const handleNextPage = () => {
    if (results && results.page !== undefined) {
      fetchPage(results.page * pageLimit);
    }
  };

  const handlePreviousPage = () => {
    if (results && results.page !== undefined && results.page > 1) {
      fetchPage((results.page - 2) * pageLimit);
    }
  };

  const handleResultClick = (resultItem: string) => {
    navigate(
      `/protein/${resultItem}-model_v4.cif?query=${encodeURIComponent(query)}`,
    );
  };

  const currentPage = results?.page || 1;
  const totalPages = results?.total
    ? Math.ceil(results.total / (results.limit || 10))
    : 1;
  const hasNextPage = currentPage < totalPages;
  const hasPreviousPage = currentPage > 1;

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

        {error && <div className="error-message">{error}</div>}

        {isLoading ? (
          <div className="loading-box">
            <p>🔄 Loading results...</p>
          </div>
        ) : results && results.results && results.results.length > 0 ? (
          <>
            <div className="results-list">
              {results.results.map((result, index) => (
                <div
                  key={index}
                  className="result-item-box"
                  onClick={() => handleResultClick(result)}
                >
                  <h3 className="result-title">{result}</h3>
                  <div className="result-arrow">→</div>
                </div>
              ))}
            </div>

            {totalPages > 1 && (
              <div className="pagination-container">
                <button
                  className="pagination-button"
                  onClick={handlePreviousPage}
                  disabled={!hasPreviousPage || isLoading}
                >
                  ← Previous
                </button>
                <span className="pagination-info">
                  Page {currentPage} of {totalPages}
                </span>
                <button
                  className="pagination-button"
                  onClick={handleNextPage}
                  disabled={!hasNextPage || isLoading}
                >
                  Next →
                </button>
              </div>
            )}
          </>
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
