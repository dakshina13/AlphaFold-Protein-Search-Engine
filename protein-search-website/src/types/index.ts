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
  results: Array<ResultItem>;
  page: number;
  limit: number;
  min_len: number;
  max_len: number;
  search_limit: number;
  species: string;
  do_ranked_search: boolean;
  search_time: string;
}

export interface ResultItem {
  rank: number;
  prot_id: number;
  prot_name: string;
  prot_desc: string;
  taxid: number;
  species: string;
  score: number;
}
