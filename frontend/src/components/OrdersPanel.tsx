"use client";

import {
  CheckCircle2,
  Clock,
  FastForward,
  Loader2,
  MapPin,
  Package,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from "lucide-react";
import { ORDER_LIFECYCLE } from "@/lib/constants";
import { formatDateTime, formatInr } from "@/lib/format";
import type { OrderRecord } from "@/lib/types";

interface OrdersPanelProps {
  orders: OrderRecord[];
  loading: boolean;
  advancingId: string | null;
  onRefresh: () => void;
  onAdvance: (orderId: string) => void;
}

const STATUS_BADGE_STYLES: Record<string, string> = {
  PLACED: "bg-sky-50 text-sky-700 border-sky-200",
  ACCEPTED: "bg-indigo-50 text-indigo-700 border-indigo-200",
  PREPARING: "bg-amber-50 text-amber-800 border-amber-200",
  OUT_FOR_DELIVERY: "bg-orange-50 text-orange-700 border-orange-200",
  DELIVERED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  CANCELLED: "bg-rose-50 text-rose-700 border-rose-200",
};

export function OrdersPanel({
  orders,
  loading,
  advancingId,
  onRefresh,
  onAdvance,
}: OrdersPanelProps) {
  if (orders.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--color-border-subtle)] bg-white px-6 py-14 text-center">
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--color-surface-muted)] text-stone-400">
          <Package className="h-5 w-5" />
        </div>
        <h3 className="text-sm font-bold text-stone-800">No orders yet</h3>
        <p className="mt-1 max-w-xs text-xs leading-relaxed text-stone-500">
          Confirm a preview from Genie to place your first order and track its
          live delivery lifecycle here.
        </p>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="mt-4 inline-flex items-center gap-1.5 rounded-xl border border-[var(--color-border-subtle)] px-3 py-1.5 text-xs font-semibold text-stone-600 transition hover:bg-stone-50"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          Refresh orders
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-3.5">
      <div className="flex items-center justify-between px-1">
        <span className="text-xs font-bold tracking-wide text-stone-500 uppercase">
          Recent Orders ({orders.length})
        </span>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="inline-flex items-center gap-1 text-[11px] font-semibold text-stone-500 transition hover:text-orange-600"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {orders.map((order) => {
        const isCancelled = order.status === "CANCELLED";
        const isDelivered = order.status === "DELIVERED";
        const isAdvancing = advancingId === order.order_id;
        const badgeStyle =
          STATUS_BADGE_STYLES[order.status] ??
          "bg-stone-100 text-stone-700 border-stone-200";

        return (
          <div
            key={order.order_id}
            className="rounded-2xl border border-[var(--color-border-subtle)] bg-white p-4 shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-1.5">
                  <h3 className="truncate text-sm font-extrabold text-stone-900">
                    {order.restaurant_name}
                  </h3>
                  <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-stone-500">
                    {order.order_id}
                  </span>
                </div>
                {order.placed_at && (
                  <p className="mt-0.5 text-[11px] text-stone-400">
                    {formatDateTime(order.placed_at)}
                  </p>
                )}
              </div>
              <span
                className={`shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-bold tracking-wide ${badgeStyle}`}
              >
                {order.status.replace(/_/g, " ")}
              </span>
            </div>

            {/* Lifecycle Progress Bar */}
            {isCancelled ? (
              <div className="mt-3 flex items-center gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                <XCircle className="h-4 w-4 shrink-0" />
                <span>
                  Order cancelled
                  {order.cancel_reason ? `: ${order.cancel_reason}` : "."}
                </span>
              </div>
            ) : (
              <div className="mt-4">
                <div className="flex items-center justify-between gap-1">
                  {ORDER_LIFECYCLE.map((stage, idx) => {
                    const completed = idx <= order.status_step;
                    const current = stage.status === order.status;
                    return (
                      <div key={stage.status} className="flex flex-1 flex-col items-center">
                        <div className="flex w-full items-center">
                          {idx > 0 && (
                            <div
                              className={`h-1 flex-1 rounded-full ${
                                completed ? "bg-orange-500" : "bg-stone-200"
                              }`}
                            />
                          )}
                          <div
                            className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-full border-2 text-[9px] font-bold transition ${
                              current
                                ? "border-orange-600 bg-orange-600 text-white shadow-sm shadow-orange-500/40"
                                : completed
                                  ? "border-orange-500 bg-orange-500 text-white"
                                  : "border-stone-200 bg-white text-stone-400"
                            }`}
                          >
                            {completed ? (
                              <CheckCircle2 className="h-3 w-3" />
                            ) : (
                              idx + 1
                            )}
                          </div>
                          {idx < ORDER_LIFECYCLE.length - 1 && (
                            <div
                              className={`h-1 flex-1 rounded-full ${
                                idx < order.status_step
                                  ? "bg-orange-500"
                                  : "bg-stone-200"
                              }`}
                            />
                          )}
                        </div>
                        <span
                          className={`mt-1.5 text-center text-[9px] font-semibold leading-tight ${
                            current
                              ? "text-orange-700"
                              : completed
                                ? "text-stone-700"
                                : "text-stone-400"
                          }`}
                        >
                          {stage.shortLabel}
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Items */}
            <ul className="mt-3 space-y-1 border-t border-[var(--color-border-subtle)] pt-2.5 text-xs">
              {order.items.map((item, idx) => (
                <li
                  key={`${order.order_id}-${item.dish_id}-${idx}`}
                  className="flex justify-between gap-2 text-stone-700"
                >
                  <span className="truncate">
                    <span className="font-semibold text-stone-900">
                      {item.quantity}×
                    </span>{" "}
                    {item.dish_name}
                  </span>
                  <span className="shrink-0 font-mono text-stone-600">
                    {formatInr(item.line_total)}
                  </span>
                </li>
              ))}
            </ul>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-border-subtle)] pt-2.5">
              <div className="space-y-0.5 text-[11px] text-stone-500">
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="font-mono font-bold text-stone-900">
                    {formatInr(order.total)}
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3 w-3 text-stone-400" />
                    ETA ~{order.eta_minutes} min
                  </span>
                  {order.high_value_confirmed && (
                    <span className="inline-flex items-center gap-0.5 rounded-full bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                      <ShieldCheck className="h-3 w-3" />
                      2× Verified
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-1 text-[10px] text-stone-400">
                  <MapPin className="h-3 w-3 shrink-0" />
                  <span className="truncate">{order.delivery_address}</span>
                </div>
              </div>

              {!isCancelled && !isDelivered && (
                <button
                  type="button"
                  disabled={isAdvancing}
                  onClick={() => onAdvance(order.order_id)}
                  className="inline-flex items-center gap-1 rounded-xl border border-orange-200 bg-orange-50 px-3 py-1.5 text-[11px] font-bold text-orange-700 transition hover:bg-orange-100 disabled:opacity-60"
                >
                  {isAdvancing ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <FastForward className="h-3 w-3" />
                  )}
                  Advance Status
                </button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
