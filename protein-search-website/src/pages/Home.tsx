import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import './Home.css';

const Home: React.FC = () => {
  const navigate = useNavigate();
  const [sequenceQuery, setSequenceQuery] = useState('');
  const [metadataQuery, setMetadataQuery] = useState('');
  const [minLength, setMinLength] = useState(0);
  const [maxLength, setMaxLength] = useState(5000);

  const handleSearch = () => {
    // Build search parameters
    const params = new URLSearchParams();
    if (sequenceQuery) params.append('sequence', sequenceQuery);
    if (metadataQuery) params.append('metadata', metadataQuery);
    params.append('minLength', minLength.toString());
    params.append('maxLength', maxLength.toString());

    // Navigate to search results (adjust route as needed)
    navigate(`/search?${params.toString()}`);
  };

  return (
    <div className="home-page">
      <header className="home-header">
        <div className="header-content">
          <h1>Protein Search</h1>
          <p className="subtitle">Search and explore protein structures from AlphaFold database</p>
        </div>
      </header>

      <div className="home-content">
        <div className="search-container">
          <div className="search-section">
            <h2>Search Parameters</h2>

            <div className="input-group">
              <label htmlFor="sequence-search" className="input-label">
                Sequence Search
              </label>
              <p className="input-description">
                Enter amino acid sequence or pattern to search within protein sequences
              </p>
              <input
                id="sequence-search"
                type="text"
                className="search-input"
                placeholder="e.g., MKFLKFSLLTAVLLSVVFAFSSCGDDDD"
                value={sequenceQuery}
                onChange={(e) => setSequenceQuery(e.target.value)}
              />
            </div>

            <div className="input-group">
              <label htmlFor="metadata-search" className="input-label">
                Metadata Search
              </label>
              <p className="input-description">
                Search by protein name, gene name, organism, or UniProt ID
              </p>
              <input
                id="metadata-search"
                type="text"
                className="search-input"
                placeholder="e.g., Hemoglobin, TP53, Homo sapiens"
                value={metadataQuery}
                onChange={(e) => setMetadataQuery(e.target.value)}
              />
            </div>

            <div className="input-group">
              <label className="input-label">
                Protein Length Filter
              </label>
              <p className="input-description">
                Filter proteins by sequence length (number of amino acid residues)
              </p>
              <div className="slider-container">
                <div className="slider-values">
                  <span className="slider-value">
                    Min: <strong>{minLength}</strong> residues
                  </span>
                  <span className="slider-value">
                    Max: <strong>{maxLength}</strong> residues
                  </span>
                </div>
                <div className="slider-wrapper">
                  <div className="slider-track">
                    <div 
                      className="slider-range"
                      style={{
                        left: `${(minLength / 5000) * 100}%`,
                        width: `${((maxLength - minLength) / 5000) * 100}%`
                      }}
                    />
                  </div>
                  <input
                    type="range"
                    min="0"
                    max="5000"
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
                    min="0"
                    max="5000"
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

            <button 
              className="search-button"
              onClick={handleSearch}
            >
              🔍 Search Proteins
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default Home;