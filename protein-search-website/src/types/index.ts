export interface SearchQuery {
  query: string;
}

export interface SearchResult {
  id: number;
  proteinName: string;
  description: string;
  score: number;
  organism: string;
}

export interface SearchResponse {
  query: string;
  total: number;
  results: Array<[number, string, string, number, string]>; // [id, proteinName, description, score, organism]
  page: number;
  limit: number;
  min_len: number;
  max_len: number;
  search_limit: number;
  species: string;
  do_ranked_search: boolean;
}