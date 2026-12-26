import type { ApiErrorBody } from '../types/api';
import { extractFilenameFromHeader } from '../utils/files';

const RAW_BASE = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';
export const API_BASE_URL = RAW_BASE.replace(/\/+$/, '');

let accessToken: string | null = null;
let onUnauthorized: (() => void) | null = null;

export function setAuthToken(token: string | null): void {
  accessToken = token;
}

export function getAuthToken(): string | null {
  return accessToken;
}

export function setUnauthorizedHandler(handler: (() => void) | null): void {
  onUnauthorized = handler;
}

export class ApiError extends Error {
  status: number;
  code: string;
  field?: string;
  filename?: string;
  query_id?: number;

  constructor(status: number, body: Partial<ApiErrorBody>, fallbackMessage: string) {
    super(formatRussianError(status, body, fallbackMessage));
    this.name = 'ApiError';
    this.status = status;
    this.code = body.code || `HTTP_${status}`;
    this.field = body.field;
    this.filename = body.filename;
    this.query_id = body.query_id;
  }
}

const DEFAULT_STATUS_MESSAGES: Record<number, string> = {
  400: 'Некорректная структура запроса.',
  401: 'Требуется вход в систему или срок сеанса истёк.',
  403: 'Недостаточно прав для выполнения операции.',
  404: 'Запрошенная запись не найдена.',
  409: 'Конфликт данных или состояния объекта.',
  413: 'Превышен допустимый размер передаваемого файла.',
  415: 'Неподдерживаемый формат файла.',
  422: 'Ошибка проверки введённых полей.',
  503: 'Сервис временно недоступен (БД или локальная служба моделей).',
};

function formatRussianError(
  status: number,
  body: Partial<ApiErrorBody>,
  fallback: string
): string {
  const base = body.message?.trim() || DEFAULT_STATUS_MESSAGES[status] || fallback;
  const parts: string[] = [base];
  if (body.field) parts.push(`Поле: ${body.field}`);
  if (body.filename) parts.push(`Файл: ${body.filename}`);
  return parts.join(' — ');
}

function buildHeaders(extra?: HeadersInit, isJson = false): Headers {
  const headers = new Headers(extra);
  if (isJson && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (accessToken && !headers.has('Authorization')) {
    headers.set('Authorization', `Bearer ${accessToken}`);
  }
  return headers;
}

async function parseErrorResponse(res: Response): Promise<ApiError> {
  let body: Partial<ApiErrorBody> = {};
  try {
    const contentType = res.headers.get('content-type') || '';
    if (contentType.includes('application/json')) {
      const parsed = (await res.json()) as Record<string, unknown>;
      if (typeof parsed.message === 'string') {
        body = parsed as Partial<ApiErrorBody>;
      } else if (typeof parsed.detail === 'string') {
        body = { code: `HTTP_${res.status}`, message: parsed.detail };
      } else if (Array.isArray(parsed.detail) && parsed.detail.length > 0) {
        const first = parsed.detail[0] as { msg?: string; loc?: unknown[] };
        const loc = Array.isArray(first.loc) ? String(first.loc[first.loc.length - 1]) : undefined;
        body = {
          code: 'VALIDATION_ERROR',
          message: first.msg || DEFAULT_STATUS_MESSAGES[422],
          field: loc,
        };
      }
    }
  } catch {
    // Ignore non-JSON error body
  }
  if (res.status === 401 && onUnauthorized && accessToken) {
    onUnauthorized();
  }
  return new ApiError(res.status, body, `Ошибка сервера (${res.status}).`);
}

export async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  options: { auth?: boolean } = {}
): Promise<T> {
  const headers = buildHeaders(init.headers, init.body !== undefined && !(init.body instanceof FormData));
  if (options.auth === false) {
    headers.delete('Authorization');
  }
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(
      0,
      { code: 'NETWORK_ERROR' },
      `Не удалось подключиться к серверу API (${API_BASE_URL}). Проверьте запуск backend.`
    );
  }
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  return (await res.json()) as T;
}

export async function requestNoContent(path: string, init: RequestInit = {}): Promise<void> {
  const headers = buildHeaders(init.headers, init.body !== undefined);
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(
      0,
      { code: 'NETWORK_ERROR' },
      `Не удалось подключиться к серверу API (${API_BASE_URL}).`
    );
  }
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
}

export async function requestBlob(
  path: string,
  fallbackFilename: string
): Promise<{ blob: Blob; filename: string }> {
  const headers = buildHeaders();
  let res: Response;
  try {
    res = await fetch(`${API_BASE_URL}${path}`, { method: 'GET', headers });
  } catch {
    throw new ApiError(
      0,
      { code: 'NETWORK_ERROR' },
      `Не удалось скачать файл с сервера API (${API_BASE_URL}).`
    );
  }
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  const blob = await res.blob();
  const filename = extractFilenameFromHeader(
    res.headers.get('content-disposition'),
    fallbackFilename
  );
  return { blob, filename };
}

export function getErrorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return 'Неизвестная ошибка при обращении к серверу.';
}
