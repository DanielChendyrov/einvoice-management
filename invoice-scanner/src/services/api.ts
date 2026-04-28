import axios from 'axios';
import AsyncStorage from '@react-native-async-storage/async-storage';
import Constants from 'expo-constants';
import { Platform } from 'react-native';
import { getLanguage } from '../i18n';

/**
 * API base URL resolution, in priority order:
 *
 *   1. `EXPO_PUBLIC_API_URL`  (from .env / shell; use this for prod or to
 *      point at a remote server).
 *   2. Auto-derive from Metro's host during Expo Go dev. When you scan the
 *      QR code, Expo Go records the dev machine's LAN IP as the "debugger
 *      host" (e.g. "192.168.1.42:8081"). Since the InvoiceApi backend runs
 *      on the SAME machine, we just reuse that IP and swap the port.
 *   3. Android emulator special IP `10.0.2.2` (maps to host's localhost).
 *   4. Plain localhost as a last resort (works for iOS simulator / web).
 */
const API_PORT = 5000;
const API_PATH = '/api';

function resolveBaseUrl(): string {
  // 1) Explicit env override — always wins.
  const fromEnv = process.env.EXPO_PUBLIC_API_URL;
  if (fromEnv && fromEnv.length > 0) return fromEnv;

  // 2) Derive from Expo Go's dev host. hostUri looks like "192.168.1.42:8081".
  //    (In SDK 49+, `expoConfig.hostUri` is set by the dev server; in older
  //    SDKs it lived on `manifest`.)
  const hostUri =
    (Constants.expoConfig as any)?.hostUri ??
    (Constants as any).expoGoConfig?.debuggerHost ??
    (Constants as any).manifest?.debuggerHost;

  if (typeof hostUri === 'string' && hostUri.length > 0) {
    const host = hostUri.split(':')[0]; // strip ":8081"
    if (host && host !== 'localhost' && host !== '127.0.0.1') {
      return `http://${host}:${API_PORT}${API_PATH}`;
    }
  }

  // 3) Android emulator — host's localhost is reachable at 10.0.2.2.
  if (Platform.OS === 'android') {
    return `http://10.0.2.2:${API_PORT}${API_PATH}`;
  }

  // 4) iOS simulator / web fallback.
  return `http://localhost:${API_PORT}${API_PATH}`;
}

export const API_BASE = resolveBaseUrl();

// Log the resolved URL in dev so you can immediately see if something looks
// off (e.g. wrong LAN IP on Wi-Fi switch).
if (__DEV__) {
  // eslint-disable-next-line no-console
  console.log(`[api] base URL = ${API_BASE}`);
}

const api = axios.create({
  baseURL: API_BASE,
  timeout: 30000,
});

// Attach JWT token + the active UI language to every request. The backend's
// RequestLocalizationMiddleware uses Accept-Language to localize its error
// messages, so the language the user sees in the UI matches the language of
// server-side validation errors.
api.interceptors.request.use(async (config) => {
  const token = await AsyncStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  config.headers['Accept-Language'] = getLanguage();
  return config;
});

// --- Auth ---

export async function login(username: string, password: string) {
  const { data } = await api.post('/auth/login', { username, password });
  await AsyncStorage.setItem('token', data.token);
  await AsyncStorage.setItem('user', JSON.stringify(data.user));
  return data;
}

export async function logout() {
  await AsyncStorage.removeItem('token');
  await AsyncStorage.removeItem('user');
}

export async function getStoredUser() {
  const raw = await AsyncStorage.getItem('user');
  return raw ? JSON.parse(raw) : null;
}

export async function getStoredToken() {
  return AsyncStorage.getItem('token');
}

// --- Scan ---

export interface UploadResult {
  scanJobId: string;
  status: string;
  message: string;
}

export interface ScanJob {
  id: string;
  originalFileName: string;
  status: string;
  ocrConfidence: number | null;
  errorMessage: string | null;
  processingTimeMs: number | null;
  createdAt: string;
  completedAt: string | null;
  invoiceId: string | null;
}

/**
 * Upload an invoice image to the API.
 * @param imageUri - Local file URI from camera or image picker
 */
export async function uploadInvoiceImage(
  imageUri: string,
  fileName?: string,
): Promise<UploadResult> {
  const formData = new FormData();

  // React Native's FormData accepts this shape for file uploads.
  formData.append('file', {
    uri: imageUri,
    name: fileName || 'invoice.jpg',
    type: 'image/jpeg',
  } as any);

  const { data } = await api.post('/scan/upload', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });

  return data;
}

/** Poll scan job status. */
export async function getScanJob(scanJobId: string): Promise<ScanJob> {
  const { data } = await api.get(`/scan/${scanJobId}`);
  return data;
}

/** List recent scan jobs. */
export async function listScanJobs(
  page = 1,
  pageSize = 20,
): Promise<{ totalCount: number; items: ScanJob[] }> {
  const { data } = await api.get('/scan', { params: { page, pageSize } });
  return data;
}

/** Get scan job image URL (for preview / download). */
export function getScanImageUrl(scanJobId: string): string {
  return `${API_BASE}/scan/${scanJobId}/image`;
}

export default api;
