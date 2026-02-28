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
    const upperSequence = sequence.toUpperCase();

    // Split query by whitespace to get individual search terms
    const searchTerms = highlightQuery
      .trim()
      .split(/\s+/)
      .filter((term) => term.length > 0);

    searchTerms.forEach((term) => {
      const startsWithCaret = term.startsWith("^");
      const endsWithDollar = term.endsWith("$");

      // Extract the actual search pattern (remove anchors)
      let pattern = term;
      if (startsWithCaret) pattern = pattern.substring(1);
      if (endsWithDollar) pattern = pattern.slice(0, -1);

      // Split pattern by periods to get segments
      const segments = pattern
        .split(".")
        .filter((segment) => segment.length > 0)
        .map((segment) => segment.replace(/[^A-Za-z]/g, "").toUpperCase())
        .filter((segment) => segment.length > 0);

      if (segments.length === 0) return;

      // Handle different anchor combinations
      if (startsWithCaret && endsWithDollar) {
        // Must match entire sequence with all segments in order
        let searchPos = 0;
        let allMatched = true;
        const tempPositions: number[] = [];

        for (const segment of segments) {
          const foundIndex = upperSequence.indexOf(segment, searchPos);
          if (foundIndex === -1 || (searchPos === 0 && foundIndex !== 0)) {
            allMatched = false;
            break;
          }
          for (let i = 0; i < segment.length; i++) {
            tempPositions.push(foundIndex + i);
          }
          searchPos = foundIndex + segment.length;
        }

        // Check if we've matched to the end of sequence
        if (allMatched && searchPos === upperSequence.length) {
          tempPositions.forEach((pos) => matchPositions.add(pos));
        }
      } else if (startsWithCaret) {
        // Must match at start
        let searchPos = 0;
        let allMatched = true;

        for (const segment of segments) {
          const foundIndex = upperSequence.indexOf(segment, searchPos);
          if (foundIndex === -1 || (searchPos === 0 && foundIndex !== 0)) {
            allMatched = false;
            break;
          }
          for (let i = 0; i < segment.length; i++) {
            matchPositions.add(foundIndex + i);
          }
          searchPos = foundIndex + segment.length;
        }
      } else if (endsWithDollar) {
        // Must match at end - work backwards or check ending
        // For simplicity, search forward and verify it ends at sequence end
        let searchPos = 0;
        const tempPositions: number[] = [];
        let lastEndPos = 0;

        for (const segment of segments) {
          const foundIndex = upperSequence.indexOf(segment, searchPos);
          if (foundIndex === -1) {
            tempPositions.length = 0;
            break;
          }
          for (let i = 0; i < segment.length; i++) {
            tempPositions.push(foundIndex + i);
          }
          searchPos = foundIndex + segment.length;
          lastEndPos = searchPos;
        }

        // Only add if the last segment ends at sequence end
        if (tempPositions.length > 0 && lastEndPos === upperSequence.length) {
          tempPositions.forEach((pos) => matchPositions.add(pos));
        }
      } else {
        // Regular search - find segments in order
        let searchStartPos = 0;

        for (const segment of segments) {
          const foundIndex = upperSequence.indexOf(segment, searchStartPos);

          if (foundIndex !== -1) {
            for (let i = 0; i < segment.length; i++) {
              matchPositions.add(foundIndex + i);
            }
            searchStartPos = foundIndex + segment.length;
          } else {
            // If any segment doesn't match, stop searching further segments
            break;
          }
        }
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
