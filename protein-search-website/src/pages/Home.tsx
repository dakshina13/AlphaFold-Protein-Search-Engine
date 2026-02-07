import React from 'react';
import SearchBar from '../components/SearchBar';
import './Home.css';

const Home: React.FC = () => {
  return (
    <div className="home">
      <h1>Protein Search</h1>
      <SearchBar />
    </div>
  );
};

export default Home;