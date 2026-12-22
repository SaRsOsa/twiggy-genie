"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Loader2,
  LogOut,
  MapPin,
  Package,
  Plus,
  Settings2,
  ShieldCheck,
  ShoppingBag,
  Users,
  UtensilsCrossed,
  Wallet,
} from "lucide-react";
import {
  ApiError,
  advanceOrderStatus,
  clearCart,
  fetchCart,
  fetchChatHistory,
  fetchOrders,
  fetchProfile,
  getStoredSessionId,
  getStoredToken,
  removeCartItem,
  setStoredSessionId,
  setStoredToken,
  streamChatTurn,
} from "@/lib/api";
import { formatAllergenLabel, formatInr } from "@/lib/format";
import type {
  AuthResponse,
  CartState,
  ChatMessageItem,
  OrderPreview,
  OrderRecord,
  PendingConfirmation,
  ToolTraceEntry,
  UserProfile,
} from "@/lib/types";
import { AuthScreen } from "./AuthScreen";
import { CartPanel } from "./CartPanel";
import { ChatPanel } from "./ChatPanel";
import { GroupOrderModal } from "./GroupOrderModal";
import { OrdersPanel } from "./OrdersPanel";
import { ProfileModal } from "./ProfileModal";

function failPendingToolCalls(
  toolCalls: ToolTraceEntry[],
  code: string,
  message: string,
): ToolTraceEntry[] {
  return toolCalls.map((tc) =>
    tc.status === "pending"
      ? {
          ...tc,
          status: "error",
          is_error: true,
          result: tc.result ?? {
            ok: false,
            error: { code, message },
          },
        }
      : tc,
  );
}

export function GenieWorkspace() {
  const [booting, setBooting] = useState(true);
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<UserProfile | null>(null);
  const [showProfileModal, setShowProfileModal] = useState(false);
  const [showGroupOrderModal, setShowGroupOrderModal] = useState(false);

  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [chatError, setChatError] = useState<string | null>(null);
  const [pendingConfirmation, setPendingConfirmation] =
    useState<PendingConfirmation | null>(null);
  const [latestPreview, setLatestPreview] = useState<OrderPreview | null>(null);
  const [lastReplyKey, setLastReplyKey] = useState<string | null>(null);

  const [rightTab, setRightTab] = useState<"cart" | "orders">("cart");
  const [cart, setCart] = useState<CartState | null>(null);
  const [orders, setOrders] = useState<OrderRecord[]>([]);
  const [cartLoading, setCartLoading] = useState(false);
  const [removingDishId, setRemovingDishId] = useState<string | null>(null);
  const [clearingCart, setClearingCart] = useState(false);
  const [ordersLoading, setOrdersLoading] = useState(false);
  const [advancingOrderId, setAdvancingOrderId] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);

  const loadWorkspaceData = useCallback(
    async (activeToken: string, preferredSessionId?: string | null) => {
      setCartLoading(true);
      setOrdersLoading(true);
      try {
        const [cartRes, ordersRes, histRes] = await Promise.all([
          fetchCart(activeToken),
          fetchOrders(activeToken),
          fetchChatHistory(preferredSessionId, activeToken),
        ]);
        setCart(cartRes);
        setOrders(ordersRes.orders);
        setSessionId(histRes.session_id);
        setStoredSessionId(histRes.session_id);
        setPendingConfirmation(histRes.pending_confirmation);
        setMessages(
          histRes.messages.map((m) => ({
            id: m.id,
            role: m.role,
            content: m.content,
            created_at: m.created_at,
            tool_calls: (m.tool_calls ?? []).map((tc, idx) => ({
              id: `${m.id}-tc-${idx}`,
              name: tc.name,
              args: tc.args ?? {},
              is_error: tc.is_error,
              blocked_by_gate: tc.blocked_by_gate,
              duration_ms: tc.duration_ms,
              status: tc.blocked_by_gate
                ? "blocked"
                : tc.is_error
                  ? "error"
                  : "ok",
            })),
          })),
        );
      } finally {
        setCartLoading(false);
        setOrdersLoading(false);
      }
    },
    [],
  );

  useEffect(() => {
    let active = true;
    const bootstrap = async () => {
      const savedToken = getStoredToken();
      if (!savedToken) {
        if (active) setBooting(false);
        return;
      }
      try {
        const profile = await fetchProfile(savedToken);
        if (!active) return;
        setToken(savedToken);
        setUser(profile);
        await loadWorkspaceData(savedToken, getStoredSessionId());
      } catch {
        if (!active) return;
        setStoredToken(null);
        setStoredSessionId(null);
      } finally {
        if (active) setBooting(false);
      }
    };
    void bootstrap();
    return () => {
      active = false;
    };
  }, [loadWorkspaceData]);

  const handleAuthenticated = async (auth: AuthResponse) => {
    setStoredToken(auth.token);
    setStoredSessionId(null);
    setToken(auth.token);
    setUser(auth.user);
    setMessages([]);
    setLatestPreview(null);
    setPendingConfirmation(null);
    setChatError(null);
    try {
      await loadWorkspaceData(auth.token, null);
    } catch {
      // Non-fatal: cart/orders will refresh on next action.
    }
  };

  const handleLogout = () => {
    abortRef.current?.abort();
    setStoredToken(null);
    setStoredSessionId(null);
    setToken(null);
    setUser(null);
    setSessionId(null);
    setMessages([]);
    setCart(null);
    setOrders([]);
    setPendingConfirmation(null);
    setLatestPreview(null);
    setChatError(null);
  };

  const handleNewChat = () => {
    abortRef.current?.abort();
    setStoredSessionId(null);
    setSessionId(null);
    setMessages([]);
    setPendingConfirmation(null);
    setLatestPreview(null);
    setChatError(null);
  };

  const refreshCart = useCallback(async () => {
    if (!token) return;
    setCartLoading(true);
    try {
      setCart(await fetchCart(token));
    } catch {
      // Keep previous state.
    } finally {
      setCartLoading(false);
    }
  }, [token]);

  const handleRemoveCartItem = async (dishId: string) => {
    if (!token || removingDishId || clearingCart || isStreaming) return;
    setRemovingDishId(dishId);
    setChatError(null);
    try {
      const updatedCart = await removeCartItem(dishId, token);
      setCart(updatedCart);
      // Any cart mutation invalidates existing confirmation_id via cart_hash.
      setPendingConfirmation(null);
      setLatestPreview(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleLogout();
        return;
      }
      setChatError(
        err instanceof ApiError
          ? err.message
          : "Could not remove item from cart.",
      );
      void refreshCart();
    } finally {
      setRemovingDishId(null);
    }
  };

  const handleClearCart = async () => {
    if (!token || removingDishId || clearingCart || isStreaming) return;
    setClearingCart(true);
    setChatError(null);
    try {
      const updatedCart = await clearCart(token);
      setCart(updatedCart);
      setPendingConfirmation(null);
      setLatestPreview(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        handleLogout();
        return;
      }
      setChatError(
        err instanceof ApiError ? err.message : "Could not clear cart.",
      );
      void refreshCart();
    } finally {
      setClearingCart(false);
    }
  };

  const refreshOrders = useCallback(async () => {
    if (!token) return;
    setOrdersLoading(true);
    try {
      const res = await fetchOrders(token);
      setOrders(res.orders);
    } catch {
      // Keep previous state.
    } finally {
      setOrdersLoading(false);
    }
  }, [token]);

  const handleAdvanceOrder = async (orderId: string) => {
    if (!token) return;
    setAdvancingOrderId(orderId);
    try {
      const updated = await advanceOrderStatus(orderId, token);
      setOrders((prev) =>
        prev.map((o) => (o.order_id === orderId ? updated : o)),
      );
    } catch (err) {
      setChatError(
        err instanceof ApiError ? err.message : "Could not advance order status.",
      );
    } finally {
      setAdvancingOrderId(null);
    }
  };

  const handleSendMessage = async (
    text: string,
    opts?: { confirmAction?: boolean },
  ) => {
    if (!token || isStreaming) return;
    setChatError(null);

    const userMsgId = `u-${Date.now()}`;
    const assistantMsgId = `a-${Date.now() + 1}`;
    const nowIso = new Date().toISOString();

    setMessages((prev) => [
      ...prev,
      {
        id: userMsgId,
        role: "user",
        content: text,
        tool_calls: [],
        created_at: nowIso,
      },
      {
        id: assistantMsgId,
        role: "assistant",
        content: "",
        tool_calls: [],
        created_at: nowIso,
        streaming: true,
      },
    ]);

    const controller = new AbortController();
    abortRef.current = controller;
    setIsStreaming(true);

    let callCounter = 0;
    let placedOrderOccurred = false;
    let sawAssistantMessage = false;
    let sawDone = false;
    let sawError = false;

    const patchAssistant = (
      updater: (msg: ChatMessageItem) => ChatMessageItem,
    ) => {
      setMessages((prev) =>
        prev.map((m) => (m.id === assistantMsgId ? updater(m) : m)),
      );
    };

    try {
      await streamChatTurn(
        {
          message: text,
          sessionId,
          confirmAction: opts?.confirmAction ?? false,
          token,
          signal: controller.signal,
        },
        {
          onToolCall: (evt) => {
            callCounter += 1;
            const entry: ToolTraceEntry = {
              id: `${assistantMsgId}-tc-${callCounter}`,
              name: evt.name,
              args: evt.args ?? {},
              status: "pending",
            };
            patchAssistant((m) => ({
              ...m,
              tool_calls: [...m.tool_calls, entry],
            }));
          },
          onToolResult: (evt) => {
            const nextStatus: ToolTraceEntry["status"] = evt.blocked_by_gate
              ? "blocked"
              : evt.is_error
                ? "error"
                : "ok";
            patchAssistant((m) => {
              const nextCalls = [...m.tool_calls];
              // Match the earliest pending entry with the same tool name.
              const matchIdx = nextCalls.findIndex(
                (c) => c.status === "pending" && c.name === evt.name,
              );
              const updatedEntry: ToolTraceEntry = {
                id:
                  matchIdx >= 0
                    ? (nextCalls[matchIdx]?.id ?? `${assistantMsgId}-r-${nextCalls.length}`)
                    : `${assistantMsgId}-r-${nextCalls.length}`,
                name: evt.name,
                args: evt.args ?? {},
                result: evt.result,
                is_error: evt.is_error,
                blocked_by_gate: evt.blocked_by_gate,
                duration_ms: evt.duration_ms,
                status: nextStatus,
              };
              if (matchIdx >= 0) {
                nextCalls[matchIdx] = updatedEntry;
              } else {
                nextCalls.push(updatedEntry);
              }
              return { ...m, tool_calls: nextCalls };
            });
          },
          onCartUpdate: (updatedCart) => {
            setCart(updatedCart);
            if (!updatedCart.empty) {
              setRightTab("cart");
            }
          },
          onAssistantMessage: (evt) => {
            sawAssistantMessage = true;
            setSessionId(evt.session_id);
            setStoredSessionId(evt.session_id);
            setPendingConfirmation(evt.pending_confirmation);
            if (evt.preview) {
              setLatestPreview(evt.preview);
            } else if (!evt.pending_confirmation) {
              setLatestPreview(null);
            }
            if (evt.placed_order) {
              placedOrderOccurred = true;
            }
            patchAssistant((m) => ({
              ...m,
              content: evt.content,
              preview: evt.preview,
              placed_order: evt.placed_order,
              streaming: false,
            }));
            setLastReplyKey(`${assistantMsgId}-${Date.now()}`);
          },
          onDone: (evt) => {
            sawDone = true;
            setSessionId(evt.session_id);
            setStoredSessionId(evt.session_id);
            setCart(evt.cart);
            setPendingConfirmation(evt.pending_confirmation);
            if (evt.preview) {
              setLatestPreview(evt.preview);
            }
            if (evt.placed_order) {
              placedOrderOccurred = true;
            }
            patchAssistant((m) => ({
              ...m,
              content: m.content || evt.reply,
              streaming: false,
              telemetry: {
                latency_ms: evt.latency_ms,
                input_tokens: evt.input_tokens,
                output_tokens: evt.output_tokens,
                estimated_cost_usd: evt.estimated_cost_usd,
                model: evt.model,
              },
            }));
          },
          onError: (evt) => {
            sawError = true;
            setChatError(`${evt.code}: ${evt.message}`);
            patchAssistant((m) => ({
              ...m,
              streaming: false,
              tool_calls: failPendingToolCalls(
                m.tool_calls,
                evt.code,
                evt.message,
              ),
              content:
                m.content ||
                `Sorry, something went wrong (${evt.code}). Please try again.`,
            }));
          },
        },
      );

      if (!sawDone && !sawError) {
        const msg =
          "Connection closed unexpectedly before Genie finished responding.";
        if (!sawAssistantMessage) {
          setChatError(msg);
        }
        patchAssistant((m) => ({
          ...m,
          streaming: false,
          tool_calls: failPendingToolCalls(
            m.tool_calls,
            "STREAM_INTERRUPTED",
            msg,
          ),
          content: m.content || `Error: ${msg}`,
        }));
      }

      if (placedOrderOccurred) {
        await refreshOrders();
        setRightTab("orders");
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") {
        patchAssistant((m) => ({
          ...m,
          streaming: false,
          tool_calls: failPendingToolCalls(
            m.tool_calls,
            "ABORTED",
            "Request was cancelled before the tool call completed.",
          ),
          content: m.content || "Stopped streaming.",
        }));
      } else {
        const msg =
          err instanceof ApiError
            ? err.message
            : "Connection lost while streaming from Genie.";
        const code =
          err instanceof ApiError ? `HTTP_${err.status}` : "STREAM_ERROR";
        setChatError(msg);
        patchAssistant((m) => ({
          ...m,
          streaming: false,
          tool_calls: failPendingToolCalls(m.tool_calls, code, msg),
          content: m.content || `Error: ${msg}`,
        }));
        if (err instanceof ApiError && err.status === 401) {
          handleLogout();
        }
      }
    } finally {
      setIsStreaming(false);
      abortRef.current = null;
    }
  };

  if (booting) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--color-canvas)]">
        <div className="flex items-center gap-2.5 rounded-2xl border border-[var(--color-border-subtle)] bg-white px-5 py-3 shadow-xs">
          <Loader2 className="h-4 w-4 animate-spin text-orange-600" />
          <span className="text-sm font-semibold text-stone-700">
            Loading Twiggy Genie…
          </span>
        </div>
      </div>
    );
  }

  if (!user || !token) {
    return <AuthScreen onAuthenticated={handleAuthenticated} />;
  }

  const cartItemCount = cart
    ? cart.items.reduce((sum, item) => sum + item.quantity, 0)
    : 0;

  return (
    <div className="flex min-h-screen flex-col bg-[var(--color-canvas)] lg:h-screen lg:overflow-hidden">
      {/* Top Sticky Header */}
      <header className="shrink-0 border-b border-[var(--color-border-subtle)] bg-white/95 backdrop-blur-xs">
        <div className="mx-auto flex max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          {/* Brand */}
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-orange-600 text-white shadow-sm shadow-orange-600/25">
              <UtensilsCrossed className="h-4.5 w-4.5" />
            </div>
            <div>
              <h1 className="text-base leading-none font-extrabold tracking-tight text-stone-950">
                Twiggy <span className="text-orange-600">Genie</span>
              </h1>
              <p className="mt-0.5 text-[10px] font-medium text-stone-500">
                Guarded AI Food Ordering
              </p>
            </div>
          </div>

          {/* Active Profile Pills */}
          <div className="hidden items-center gap-1.5 text-[11px] font-semibold md:flex">
            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--color-border-subtle)] bg-[var(--color-canvas)] px-2.5 py-1 text-stone-700">
              <MapPin className="h-3 w-3 text-orange-500" />
              {user.city}
            </span>
            <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-1 uppercase text-emerald-800">
              {user.diet}
            </span>
            {user.allergens.length > 0 && (
              <span
                className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-2.5 py-1 text-rose-700"
                title={user.allergens.map(formatAllergenLabel).join(", ")}
              >
                <ShieldCheck className="h-3 w-3" />
                No {user.allergens.map(formatAllergenLabel).slice(0, 2).join(", ")}
                {user.allergens.length > 2 ? ` +${user.allergens.length - 2}` : ""}
              </span>
            )}
            <span className="inline-flex items-center gap-1 rounded-full border border-[var(--color-border-subtle)] bg-[var(--color-canvas)] px-2.5 py-1 font-mono text-stone-700">
              <Wallet className="h-3 w-3 text-stone-400" />
              {formatInr(user.default_budget)}
            </span>
          </div>

          {/* Header Actions */}
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setShowGroupOrderModal(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-orange-200 bg-orange-50 px-3 py-1.5 text-xs font-bold text-orange-700 transition hover:bg-orange-100"
            >
              <Users className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Group Order</span>
            </button>
            <button
              type="button"
              onClick={handleNewChat}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--color-border-subtle)] bg-white px-3 py-1.5 text-xs font-semibold text-stone-700 transition hover:bg-stone-50"
            >
              <Plus className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">New chat</span>
            </button>
            <button
              type="button"
              onClick={() => setShowProfileModal(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--color-border-subtle)] bg-white px-3 py-1.5 text-xs font-semibold text-stone-700 transition hover:border-orange-300 hover:text-orange-700"
            >
              <Settings2 className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">{user.name}</span>
            </button>
            <button
              type="button"
              onClick={handleLogout}
              title="Log out"
              aria-label="Log out"
              className="inline-flex items-center justify-center rounded-xl border border-[var(--color-border-subtle)] bg-white p-1.5 text-stone-500 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </header>

      {/* Main 2-Column Workspace */}
      <main className="mx-auto grid w-full max-w-[1440px] flex-1 gap-4 p-4 sm:p-5 lg:min-h-0 lg:grid-cols-12">
        {/* Left: Streaming Genie Chat */}
        <div className="lg:col-span-7 lg:min-h-0">
          <ChatPanel
            messages={messages}
            isStreaming={isStreaming}
            pendingConfirmation={pendingConfirmation}
            latestPreview={latestPreview}
            error={chatError}
            onSend={handleSendMessage}
            onStop={() => abortRef.current?.abort()}
            onClearError={() => setChatError(null)}
            lastAssistantReplyKey={lastReplyKey}
          />
        </div>

        {/* Right: Live Cart & Order Tracker Tabs */}
        <aside className="flex flex-col overflow-hidden rounded-3xl border border-[var(--color-border-subtle)] bg-[var(--color-surface-muted)]/60 lg:col-span-5 lg:min-h-0">
          <div className="shrink-0 border-b border-[var(--color-border-subtle)] bg-white p-2">
            <div className="grid grid-cols-2 gap-1 rounded-2xl bg-[var(--color-surface-muted)] p-1">
              <button
                type="button"
                onClick={() => setRightTab("cart")}
                className={`inline-flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold transition ${
                  rightTab === "cart"
                    ? "bg-white text-stone-900 shadow-xs"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                <ShoppingBag className="h-3.5 w-3.5 text-orange-600" />
                Cart
                {cartItemCount > 0 && (
                  <span className="rounded-full bg-orange-600 px-1.5 py-0.5 font-mono text-[10px] text-white">
                    {cartItemCount}
                  </span>
                )}
              </button>
              <button
                type="button"
                onClick={() => setRightTab("orders")}
                className={`inline-flex items-center justify-center gap-1.5 rounded-xl px-3 py-2 text-xs font-bold transition ${
                  rightTab === "orders"
                    ? "bg-white text-stone-900 shadow-xs"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                <Package className="h-3.5 w-3.5 text-orange-600" />
                Orders
                {orders.length > 0 && (
                  <span className="rounded-full bg-stone-800 px-1.5 py-0.5 font-mono text-[10px] text-white">
                    {orders.length}
                  </span>
                )}
              </button>
            </div>
          </div>

          <div className="nice-scroll flex-1 overflow-y-auto p-4">
            {rightTab === "cart" ? (
              <CartPanel
                cart={cart}
                loading={cartLoading}
                disabled={isStreaming}
                mutatingDishId={removingDishId}
                clearing={clearingCart}
                onRefresh={() => void refreshCart()}
                onRemoveItem={(dishId) => void handleRemoveCartItem(dishId)}
                onClearCart={() => void handleClearCart()}
              />
            ) : (
              <OrdersPanel
                orders={orders}
                loading={ordersLoading}
                advancingId={advancingOrderId}
                onRefresh={() => void refreshOrders()}
                onAdvance={(id) => void handleAdvanceOrder(id)}
              />
            )}
          </div>
        </aside>
      </main>

      {showProfileModal && (
        <ProfileModal
          user={user}
          token={token}
          onClose={() => setShowProfileModal(false)}
          onSaved={(updated) => {
            setUser(updated);
            void refreshCart();
          }}
        />
      )}

      {showGroupOrderModal && (
        <GroupOrderModal
          token={token}
          city={user.city}
          defaultRestaurantId={cart?.restaurant?.is_open ? cart.restaurant.id : null}
          onClose={() => setShowGroupOrderModal(false)}
        />
      )}
    </div>
  );
}
