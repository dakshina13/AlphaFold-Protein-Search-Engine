import React from "react";
import "./ProteinSequence.css";

interface ProteinSequence {
  sequence: string;
  highlightQuery?: string;
}

const ProteinSequence: React.FC<ProteinSequence> = ({
  sequence,
  highlightQuery = "",
}) => {
  const blockSize = 10;
  const blocksPerRow = 6;
  const charsPerRow = blocksPerRow * blockSize;

  // Find all match positions if query is provided
  const matchPositions = new Set<number>();
  if (highlightQuery && highlightQuery.length > 0) {
    // Extract alphabetic sequences from the query (splits on non-alphabetic chars)
    const alphabeticParts = highlightQuery
      .split(/[^A-Za-z]+/)
      .filter(part => part.length > 0)
      .map(part => part.toUpperCase());

    const upperSequence = sequence.toUpperCase();

    // Find matches for each alphabetic part
    alphabeticParts.forEach(searchTerm => {
      let startIndex = 0;

      while (startIndex < upperSequence.length) {
        const foundIndex = upperSequence.indexOf(searchTerm, startIndex);
        if (foundIndex === -1) break;

        // Mark all positions in this match
        for (let i = 0; i < searchTerm.length; i++) {
          matchPositions.add(foundIndex + i);
        }

        startIndex = foundIndex + 1;
      }
    });
  }

  const rows: Array<{
    lineNumber: number;
    blocks: Array<{
      text: string;
      position: number | null;
      highlightIndices: number[];
    }>;
  }> = [];

  for (let i = 0; i < sequence.length; i += charsPerRow) {
    const lineSeq = sequence.substring(i, i + charsPerRow);
    const blocks: Array<{
      text: string;
      position: number | null;
      highlightIndices: number[];
    }> = [];

    for (let j = 0; j < blocksPerRow; j++) {
      const blockStart = j * blockSize;
      const block = lineSeq.substring(blockStart, blockStart + blockSize);

      if (block.length > 0) {
        const absolutePos = i + blockStart;
        const blockEnd = absolutePos + block.length;

        // Check which characters in this block should be highlighted
        const highlightIndices: number[] = [];
        for (let k = 0; k < block.length; k++) {
          if (matchPositions.has(absolutePos + k)) {
            highlightIndices.push(k);
          }
        }

        blocks.push({
          text: block,
          position: blockEnd,
          highlightIndices,
        });
      } else {
        blocks.push({
          text: "",
          position: null,
          highlightIndices: [],
        });
      }
    }

    rows.push({
      lineNumber: i + 1,
      blocks,
    });
  }

  const renderBlockText = (text: string, highlightIndices: number[]) => {
    if (highlightIndices.length === 0) {
      return text;
    }

    const chars = text.split("");
    return chars.map((char, idx) => (
      <span
        key={idx}
        className={highlightIndices.includes(idx) ? "highlighted-char" : ""}
      >
        {char}
      </span>
    ));
  };

  return (
    <div className="sequence-display-container">
      {rows.map((row, rowIdx) => (
        <div key={rowIdx} className="sequence-grid-row">
          <div className="sequence-line-number">{row.lineNumber}</div>
          <div className="sequence-blocks-grid">
            {row.blocks.map((block, blockIdx) => (
              <div key={blockIdx} className="sequence-block-wrapper">
                {block.position !== null && (
                  <div className="sequence-position-label">
                    {block.position}
                  </div>
                )}
                <div className="sequence-block-text">
                  {block.text
                    ? renderBlockText(block.text, block.highlightIndices)
                    : "\u00A0".repeat(blockSize)}
                </div>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
};

export default ProteinSequence;