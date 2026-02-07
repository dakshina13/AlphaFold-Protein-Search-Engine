import React, { useState, useEffect } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import SearchBar from "../components/SearchBar";
import type { SearchResponse } from "../types";
import "./SearchResults.css";

const SearchResults: React.FC = () => {
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const [results, setResults] = useState<SearchResponse | null>(
    location.state?.results || null,
  );
  const query = searchParams.get("q") || "";

  // Update results when location state changes
  useEffect(() => {
    if (location.state?.results) {
      setResults(location.state.results);
    }
  }, [location.state]);

  return (
    <div className="search-results">
      <div className="search-results-header">
        <SearchBar />
      </div>
      
      <div className="results-container">
        {query && (
          <h2>Search results for: "{query}"</h2>
        )}
        
        {results && results.results && results.results.length > 0 ? (
          <>
            <p className="results-count">
              Found {results.total || results.results.length} results
            </p>
            <div className="results-list">
              {results.results.map((result) => (
                <div key={result.id} className="result-item">
                  <h3>{result.title}</h3>
                  {result.description && <p>{result.description}</p>}
                </div>
              ))}
            </div>
          </>
        ) : (
          <p className="no-results">No results found</p>
        )}
      </div>
    </div>
  );
};

export default SearchResults;
