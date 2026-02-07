import { apiClient } from './client';

export interface SearchResult {
  // Define the structure based on your API response
  id: string;
  name: string;
  description?: string;
  // Add other fields as needed
}

export interface SearchResponse {
  results: SearchResult[];
  total?: number;
  // Add other response fields as needed
}

export const searchService = {
  search: async (query: string): Promise<SearchResponse> => {
    const response = await apiClient.get('/api/v1/search', {
      params: { q: query },
    });
    return response.data;
  },
};