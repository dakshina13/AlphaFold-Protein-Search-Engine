export interface SearchQuery {
  query: string;
}

export interface SearchResult {
  id: number;
  title: string;
  description?: string;
  
}

export interface SearchResponse {
  results: SearchResult[];
  total?: number;
}