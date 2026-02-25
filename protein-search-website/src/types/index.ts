export interface SearchQuery {
  query: string;
}

export interface SearchResult {
  id: number;
  title: string;
  description?: string;
}

export interface SearchResponse {
  results: string[];
  total?: number;
  query: string;
  page: 1;
  limit: 10;
  min_len: 0;
  max_len: 50000;
  search_limit: 10;
  species: "";
  do_ranked_search: true;
}
