import axios from 'axios';

/**
 * One place for every backend URL.
 *
 * In development REACT_APP_API_URL is empty, so requests go to the same origin
 * ("/api/...") and the CRA dev-server proxy in package.json forwards them to Spring Boot.
 * For a deployed build, set REACT_APP_API_URL to the backend's public URL.
 */
const api = axios.create({
  baseURL: process.env.REACT_APP_API_URL || '',
  timeout: 15000,
});

/** Python AI recommender (see frontend/.env.development for the local default). */
export const AI_RECOMMEND_URL =
  process.env.REACT_APP_AI_API_URL || 'http://localhost:8001/recommend-pg';

/** Readable message from an axios error, preferring the server's own reason. */
export const errorMessage = (error, fallback = 'Something went wrong. Please try again.') =>
  error?.response?.data?.message || fallback;

export default api;
