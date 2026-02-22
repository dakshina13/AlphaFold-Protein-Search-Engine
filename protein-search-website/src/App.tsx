import './App.css';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import Home from './pages/Home';
import SearchResults from './pages/SearchResults';
import ProteinStructure from './pages/ProteinStructure';

function App() {
  return (
    <BrowserRouter>
      <div className="App">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/search" element={<SearchResults />} />
          <Route path="/protein/:filename" element={<ProteinStructure />} />
        </Routes>
      </div>
    </BrowserRouter>
  );
}

export default App;