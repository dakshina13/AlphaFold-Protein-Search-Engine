import React from 'react';
import { useSearchParams } from 'react-router-dom';
import './SearchResults.css';

const SearchResults: React.FC = () => {
  const [searchParams] = useSearchParams();
  const query = searchParams.get('q') || '';

  return (
    <div className="search-results">
      <h1>Search Results for: {query}</h1>
      {/* Add your results here */}
    </div>
  );
};

export default SearchResults;