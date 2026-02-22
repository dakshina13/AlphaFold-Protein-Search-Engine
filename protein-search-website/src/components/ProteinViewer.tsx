import React, { useEffect, useRef } from 'react';
import * as $3Dmol from '3dmol';
import type { ProteinStructureResponse } from '../types/protein';
import './ProteinViewer.css';

interface ProteinViewerProps {
  proteinData: ProteinStructureResponse;
  style?: 'cartoon' | 'stick' | 'sphere' | 'line';
  colorScheme?: 'spectrum' | 'bfactor';
  height?: string;
}

const ProteinViewer: React.FC<ProteinViewerProps> = ({ 
  proteinData, 
  style = 'cartoon',
  colorScheme = 'spectrum',
  height = '600px'
}) => {
  const viewerRef = useRef<HTMLDivElement>(null);
  const viewer3DRef = useRef<any>(null);

  useEffect(() => {
    if (!viewerRef.current || !proteinData.pdb_data) return;

    // Initialize 3Dmol viewer with better defaults
    const config = { 
      backgroundColor: 'white',
      antialias: true,
      camerax: 0,
      cameray: 0,
      cameraz: 0
    };
    viewer3DRef.current = $3Dmol.createViewer(viewerRef.current, config);

    const viewer = viewer3DRef.current;
    
    // Load PDB data and ensure proper parsing
    viewer.addModel(proteinData.pdb_data, 'pdb', { 
      doAssembly: true,
      normalizeAssembly: true,
      duplicateAssemblyAtoms: true
    });

    // Determine color configuration based on scheme
    let colorConfig: any;
    
    switch (colorScheme) {
      case 'spectrum':
        colorConfig = 'spectrum';
        break;
      case 'bfactor':
        colorConfig = { 
          colorscheme: {
            prop: 'b',
            gradient: 'roygb',
            min: 0,
            max: 100
          }
        };
        break;
      default:
        colorConfig = 'spectrum';
    }

    // Apply visualization style with color
    let styleConfig: any = {};
    
    switch (style) {
      case 'cartoon':
        styleConfig = { 
          cartoon: { 
            color: typeof colorConfig === 'string' ? colorConfig : undefined,
            ...(typeof colorConfig === 'object' ? colorConfig : {}),
            thickness: 0.8,
            arrows: true
          } 
        };
        break;
      case 'stick':
        styleConfig = { 
          stick: { 
            radius: 0.15,
            color: typeof colorConfig === 'string' ? colorConfig : undefined,
            ...(typeof colorConfig === 'object' ? colorConfig : {})
          } 
        };
        break;
      case 'sphere':
        styleConfig = { 
          sphere: { 
            scale: 0.25,
            color: typeof colorConfig === 'string' ? colorConfig : undefined,
            ...(typeof colorConfig === 'object' ? colorConfig : {})
          } 
        };
        break;
      case 'line':
        styleConfig = { 
          line: { 
            linewidth: 1,
            color: typeof colorConfig === 'string' ? colorConfig : undefined,
            ...(typeof colorConfig === 'object' ? colorConfig : {})
          } 
        };
        break;
    }

    viewer.setStyle({}, styleConfig);
    viewer.zoomTo();
    viewer.render();
    viewer.zoom(1.2);  // Slight zoom for better initial view

    return () => {
      if (viewer3DRef.current) {
        viewer3DRef.current.clear();
      }
    };
  }, [proteinData.pdb_data, style, colorScheme]);

  if (!proteinData.pdb_data) {
    return (
      <div className="viewer-error">
        <p>No PDB data available for visualization</p>
      </div>
    );
  }

  return (
    <div className="protein-viewer-wrapper">
      <div 
        ref={viewerRef} 
        className="protein-viewer-3d"
        style={{ height, width: '100%', position: 'relative' }}
      />
      <div className="viewer-info">
        <span>Style: {style}</span>
        <span>Color: {colorScheme}</span>
        <span>Atoms: {proteinData.atoms.length.toLocaleString()}</span>
      </div>
    </div>
  );
};

export default ProteinViewer;