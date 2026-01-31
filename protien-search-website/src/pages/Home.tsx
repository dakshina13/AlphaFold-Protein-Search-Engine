import React from 'react';
import SearchBar from '../components/SearchBar';
import './Home.css';

const Home: React.FC = () => {
  return (
    <div className="home">
      <SearchBar />
    </div>
  );
};

export default Home;