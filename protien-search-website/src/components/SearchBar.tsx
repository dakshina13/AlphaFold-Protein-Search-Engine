import React from "react";
import "./SearchBar.css";
import { useNavigate } from "react-router-dom";
import SearchButton from "./SearchButton";

const SearchBar: React.FC = () => {
  const [query, setQuery] = React.useState("");
  const navigate = useNavigate();

  const handleSearch = () => {
    if (query.trim()) {
      navigate(`/search?q=${encodeURIComponent(query)}`);
    }
  };

  return (
    <div className="search-bar">
      <input
        type="text"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search..."
        className="search-input"
      />
      <SearchButton onClick={handleSearch} />
    </div>
  );
};

export default SearchBar;
