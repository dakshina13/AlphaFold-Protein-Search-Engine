import React from 'react';
import { useSearchParams } from 'react-router-dom';
import SearchBar from '../components/SearchBar';
import './SearchResults.css';

const SearchResults: React.FC = () => {
  const [searchParams] = useSearchParams();
  const query = searchParams.get('q') || '';

  // Mock results - replace with actual API call
  const mockResults = [
    { id: 1, title: 'Result 1', url: 'https://example.com/1', description: 'This is a sample result description for result 1...' },
    { id: 2, title: 'Result 2', url: 'https://example.com/2', description: 'This is a sample result description for result 2...' },
    { id: 3, title: 'Result 3', url: 'https://example.com/3', description: 'This is a sample result description for result 3...' },
  ];

  return (
    <div className="search-results-page">
      <header className="search-header">
        <div className="header-content">
          <h1 className="logo">Protein Search</h1>
          <div className="header-search">
            <SearchBar />
          </div>
        </div>
      </header>
      
      <main className="results-container">
        <p className="results-info">About {mockResults.length} results for "{query}"</p>
        
        <div className="results-list">
          {mockResults.map((result) => (
            <div key={result.id} className="result-item">
              <a href={result.url} className="result-url">{result.url}</a>
              <h2 className="result-title">
                <a href={result.url}>{result.title}</a>
              </h2>
              <p className="result-description">{result.description}</p>
            </div>
          ))}
        </div>
      </main>
    </div>
  );
};

export default SearchResults;