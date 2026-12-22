import {
  API_BASE_URL,
  SESSION_STORAGE_KEY,
  TOKEN_STORAGE_KEY,
} from "./constants";
import type {
  AuthResponse,
  CartState,
  ChatHistoryResponse,
  ChatSseHandlers,
  Diet,
  GroupOrderSummary,
  LoginPayload,
  OrderRecord,
  OrdersResponse,
  PlaceGroupOrderResponse,
  ProfileUpdatePayload,
  RestaurantsResponse,
  SignupPayload,
  SseAssistantMessageEvent,
  SseDoneEvent,
  SseErrorEvent,
  SseToolCallEvent,
  SseToolResultEvent,
  UserProfile,
} from "./types";

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

function isBrowser(): boolean {
  return typeof window !== "undefined";
}

export function getStoredToken(): string | null {
  if (!isBrowser()) return null;
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  if (!isBrowser()) return;
  try {
    if (token) {
      window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors (private mode / quota).
  }
}

export function getStoredSessionId(): string | null {
  if (!isBrowser()) return null;
  try {
    return window.localStorage.getItem(SESSION_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredSessionId(sessionId: string | null): void {
  if (!isBrowser()) return;
  try {
    if (sessionId) {
      window.localStorage.setItem(SESSION_STORAGE_KEY, sessionId);
    } else {
      window.localStorage.removeItem(SESSION_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors.
  }
}

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as {
      detail?: string | Array<{ msg?: string }>;
      message?: string;
    };
    if (typeof body.detail === "string" && body.detail) return body.detail;
    if (Array.isArray(body.detail) && body.detail.length > 0) {
      const first = body.detail[0];
      if (first?.msg) return first.msg;
    }
    if (typeof body.message === "string" && body.message) return body.message;
  } catch {
    // Fall back to status text.
  }
  return `Request failed (${response.status})`;
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const activeToken = token ?? getStoredToken();
  if (activeToken) {
    headers.set("Authorization", `Bearer ${activeToken}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    throw new ApiError(await parseErrorMessage(response), response.status);
  }

  return (await response.json()) as T;
}

export function signupUser(payload: SignupPayload): Promise<AuthResponse> {
  return apiFetch<AuthResponse>(
    "/api/auth/signup",
    { method: "POST", body: JSON.stringify(payload) },
    null,
  );
}

export function loginUser(payload: LoginPayload): Promise<AuthResponse> {
  return apiFetch<AuthResponse>(
    "/api/auth/login",
    { method: "POST", body: JSON.stringify(payload) },
    null,
  );
}

export function fetchProfile(token?: string | null): Promise<UserProfile> {
  return apiFetch<UserProfile>("/api/profile", { method: "GET" }, token);
}

export function updateProfile(
  payload: ProfileUpdatePayload,
  token?: string | null,
): Promise<UserProfile> {
  return apiFetch<UserProfile>(
    "/api/profile",
    { method: "PUT", body: JSON.stringify(payload) },
    token,
  );
}

export function fetchCart(token?: string | null): Promise<CartState> {
  return apiFetch<CartState>("/api/cart", { method: "GET" }, token);
}

export function removeCartItem(
  dishId: string,
  token?: string | null,
): Promise<CartState> {
  return apiFetch<CartState>(
    `/api/cart/items/${encodeURIComponent(dishId)}`,
    { method: "DELETE" },
    token,
  );
}

export function clearCart(token?: string | null): Promise<CartState> {
  return apiFetch<CartState>("/api/cart", { method: "DELETE" }, token);
}

export function fetchOrders(token?: string | null): Promise<OrdersResponse> {
  return apiFetch<OrdersResponse>("/api/orders", { method: "GET" }, token);
}

export function fetchRestaurants(
  params?: { city?: string; openOnly?: boolean; limit?: number; query?: string },
  token?: string | null,
): Promise<RestaurantsResponse> {
  const qs = new URLSearchParams();
  if (params?.city) qs.set("city", params.city);
  if (params?.openOnly) qs.set("open_only", "true");
  if (params?.limit) qs.set("limit", String(params.limit));
  if (params?.query) qs.set("query", params.query);
  const query = qs.toString();
  return apiFetch<RestaurantsResponse>(
    `/api/restaurants${query ? `?${query}` : ""}`,
    { method: "GET" },
    token,
  );
}

export function createGroupOrder(
  restaurantId: string,
  token?: string | null,
): Promise<GroupOrderSummary> {
  return apiFetch<GroupOrderSummary>(
    "/api/group-orders",
    { method: "POST", body: JSON.stringify({ restaurant_id: restaurantId }) },
    token,
  );
}

export function fetchGroupOrder(
  code: string,
  token?: string | null,
): Promise<GroupOrderSummary> {
  return apiFetch<GroupOrderSummary>(
    `/api/group-orders/${encodeURIComponent(code)}`,
    { method: "GET" },
    token,
  );
}

export function addGroupOrderItem(
  code: string,
  payload: {
    member_name: string;
    diet: Diet;
    allergens: string[];
    dish_id: string;
    quantity: number;
  },
  token?: string | null,
): Promise<GroupOrderSummary> {
  return apiFetch<GroupOrderSummary>(
    `/api/group-orders/${encodeURIComponent(code)}/items`,
    { method: "POST", body: JSON.stringify(payload) },
    token,
  );
}

export function deleteGroupOrderItem(
  code: string,
  itemId: number,
  token?: string | null,
): Promise<GroupOrderSummary> {
  return apiFetch<GroupOrderSummary>(
    `/api/group-orders/${encodeURIComponent(code)}/items/${itemId}`,
    { method: "DELETE" },
    token,
  );
}

export function placeGroupOrder(
  code: string,
  confirmHighValue: boolean,
  token?: string | null,
): Promise<PlaceGroupOrderResponse> {
  return apiFetch<PlaceGroupOrderResponse>(
    `/api/group-orders/${encodeURIComponent(code)}/place`,
    {
      method: "POST",
      body: JSON.stringify({ confirm_high_value: confirmHighValue }),
    },
    token,
  );
}

export function advanceOrderStatus(
  orderId: string,
  token?: string | null,
): Promise<OrderRecord> {
  return apiFetch<OrderRecord>(
    `/api/orders/${encodeURIComponent(orderId)}/advance`,
    { method: "POST" },
    token,
  );
}

export function fetchChatHistory(
  sessionId?: string | null,
  token?: string | null,
): Promise<ChatHistoryResponse> {
  const params = new URLSearchParams();
  if (sessionId) params.set("session_id", sessionId);
  params.set("limit", "40");
  const qs = params.toString();
  return apiFetch<ChatHistoryResponse>(
    `/api/chat/history${qs ? `?${qs}` : ""}`,
    { method: "GET" },
    token,
  );
}

function dispatchSseEvent(
  eventName: string,
  rawData: string,
  handlers: ChatSseHandlers,
): void {
  if (!rawData) return;
  let parsed: unknown;
  try {
    parsed = JSON.parse(rawData);
  } catch {
    return;
  }

  switch (eventName) {
    case "tool_call":
      handlers.onToolCall?.(parsed as SseToolCallEvent);
      break;
    case "tool_result":
      handlers.onToolResult?.(parsed as SseToolResultEvent);
      break;
    case "cart_update":
      handlers.onCartUpdate?.(parsed as CartState);
      break;
    case "assistant_message":
      handlers.onAssistantMessage?.(parsed as SseAssistantMessageEvent);
      break;
    case "done":
      handlers.onDone?.(parsed as SseDoneEvent);
      break;
    case "error":
      handlers.onError?.(parsed as SseErrorEvent);
      break;
    default:
      break;
  }
}

/**
 * Stream one Genie chat turn via `fetch` + `ReadableStream` SSE parsing.
 * Required instead of `EventSource` so we can send the Bearer JWT header and POST body.
 */
export async function streamChatTurn(
  params: {
    message: string;
    sessionId?: string | null;
    confirmAction?: boolean;
    token?: string | null;
    signal?: AbortSignal;
  },
  handlers: ChatSseHandlers,
): Promise<void> {
  const activeToken = params.token ?? getStoredToken();
  if (!activeToken) {
    throw new ApiError("Not authenticated. Please log in.", 401);
  }

  const response = await fetch(`${API_BASE_URL}/api/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
      Authorization: `Bearer ${activeToken}`,
    },
    body: JSON.stringify({
      message: params.message,
      session_id: params.sessionId ?? null,
      confirm_action: Boolean(params.confirmAction),
    }),
    signal: params.signal,
  });

  if (!response.ok) {
    throw new ApiError(await parseErrorMessage(response), response.status);
  }

  const body = response.body;
  if (!body) {
    throw new ApiError("Streaming response body is unavailable.", 500);
  }

  const reader = body.getReader();
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      // Normalize CRLF just in case a proxy emits \r\n\r\n.
      buffer = buffer.replace(/\r\n/g, "\n");

      let separatorIndex = buffer.indexOf("\n\n");
      while (separatorIndex !== -1) {
        const block = buffer.slice(0, separatorIndex);
        buffer = buffer.slice(separatorIndex + 2);

        let eventName = "message";
        const dataLines: string[] = [];

        for (const line of block.split("\n")) {
          if (!line || line.startsWith(":")) continue;
          if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLines.push(line.slice(5).trimStart());
          }
        }

        if (dataLines.length > 0) {
          dispatchSseEvent(eventName, dataLines.join("\n"), handlers);
        }

        separatorIndex = buffer.indexOf("\n\n");
      }
    }

    // Flush any trailing block if stream ended without a trailing blank line.
    const trimmed = buffer.trim();
    if (trimmed) {
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of trimmed.split("\n")) {
        if (!line || line.startsWith(":")) continue;
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trimStart());
        }
      }
      if (dataLines.length > 0) {
        dispatchSseEvent(eventName, dataLines.join("\n"), handlers);
      }
    }
  } finally {
    reader.releaseLock();
  }
}
