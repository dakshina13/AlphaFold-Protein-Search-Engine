import React from "react";
import "./SearchButton.css";

interface SearchButtonProps {
  onClick: () => void;
  isDisabled?: boolean;
}

const SearchButton: React.FC<SearchButtonProps> = ({
  onClick,
  isDisabled = false,
}) => {
  return (
    <button className="search-button" onClick={onClick} disabled={isDisabled}>
      {isDisabled ? "Searching..." : "Search"}
    </button>
  );
};

export default SearchButton;
