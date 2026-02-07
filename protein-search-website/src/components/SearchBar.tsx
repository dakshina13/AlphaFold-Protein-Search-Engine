import React, { useState, useEffect } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import SearchButton from "./SearchButton";
import "./SearchBar.css";
import { searchService } from "../api/searchService";

const SearchBar: React.FC = () => {
  const [searchParams] = useSearchParams();
  const [query, setQuery] = useState(searchParams.get("q") || "");
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    setQuery(searchParams.get("q") || "");
  }, [searchParams]);

  const handleSearch = async () => {
    if (!query.trim()) return;

    setIsLoading(true);
    setError(null);

    try {
      const response = await searchService.search(query);
      navigate(`/search?q=${encodeURIComponent(query)}`, {
        state: { results: response, query },
      });
    } catch (err) {
      setError("Failed to fetch results. Please try again.");
      console.error("Search error:", err);
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="search-bar-container">
      <div className="search-bar">
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleSearch()}
          placeholder="Search proteins..."
          className="search-input"
          disabled={isLoading}
        />
        <SearchButton onClick={handleSearch} isDisabled={isLoading} />
      </div>
      {error && <div className="error-message">{error}</div>}
      {isLoading && <div className="loading">Searching...</div>}
    </div>
  );
};

export default SearchBar;
