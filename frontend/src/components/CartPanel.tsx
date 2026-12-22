"use client";

import {
  AlertTriangle,
  Clock,
  Loader2,
  MapPin,
  RefreshCw,
  ShieldAlert,
  ShoppingBag,
  Star,
  Trash2,
} from "lucide-react";
import { formatAllergenLabel, formatInr } from "@/lib/format";
import type { CartState } from "@/lib/types";

interface CartPanelProps {
  cart: CartState | null;
  loading: boolean;
  disabled?: boolean;
  mutatingDishId?: string | null;
  clearing?: boolean;
  onRefresh: () => void;
  onRemoveItem: (dishId: string) => void;
  onClearCart: () => void;
}

export function CartPanel({
  cart,
  loading,
  disabled = false,
  mutatingDishId = null,
  clearing = false,
  onRefresh,
  onRemoveItem,
  onClearCart,
}: CartPanelProps) {
  const busy = disabled || loading || clearing || Boolean(mutatingDishId);
  if (!cart || cart.empty) {
    return (
      <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[var(--color-border-subtle)] bg-white px-6 py-14 text-center">
        <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--color-surface-muted)] text-stone-400">
          <ShoppingBag className="h-5 w-5" />
        </div>
        <h3 className="text-sm font-bold text-stone-800">Your cart is empty</h3>
        <p className="mt-1 max-w-xs text-xs leading-relaxed text-stone-500">
          Ask Genie for a dish, cuisine, or budget in English or Hinglish. Cart
          updates stream here live as MCP tools execute.
        </p>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="mt-4 inline-flex items-center gap-1.5 rounded-xl border border-[var(--color-border-subtle)] px-3 py-1.5 text-xs font-semibold text-stone-600 transition hover:bg-stone-50"
        >
          <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
          Sync cart
        </button>
      </div>
    );
  }

  const overBudgetBy =
    cart.over_budget_by > 0
      ? cart.over_budget_by
      : cart.default_budget > 0 && cart.total > cart.default_budget
        ? cart.total - cart.default_budget
        : 0;

  return (
    <div className="space-y-3.5">
      {/* Restaurant Banner */}
      {cart.restaurant && (
        <div className="rounded-2xl border border-[var(--color-border-subtle)] bg-white p-4">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="flex items-center gap-2">
                <h3 className="text-sm font-extrabold text-stone-900">
                  {cart.restaurant.name}
                </h3>
                <span className="rounded bg-stone-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-stone-500">
                  {cart.restaurant.id}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-stone-500">
                {cart.restaurant.cuisine} · {cart.restaurant.city}
              </p>
            </div>
            <div className="flex flex-col items-end gap-1">
              <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-bold text-emerald-700">
                <Star className="h-3 w-3 fill-emerald-600 text-emerald-600" />
                {cart.restaurant.rating.toFixed(1)}
              </span>
              <span
                className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                  cart.restaurant.is_open
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-rose-50 text-rose-700"
                }`}
              >
                {cart.restaurant.is_open ? "Open" : "Closed"}
              </span>
            </div>
          </div>
          <div className="mt-3 flex flex-wrap gap-3 border-t border-[var(--color-border-subtle)] pt-2.5 text-[11px] text-stone-500">
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3.5 w-3.5 text-orange-500" />
              ETA ~{cart.eta_minutes} min
            </span>
            <span className="inline-flex items-center gap-1">
              <MapPin className="h-3.5 w-3.5 text-stone-400" />
              {cart.distance_km.toFixed(1)} km away
            </span>
          </div>
        </div>
      )}

      {/* Warnings */}
      {cart.guardrail_warnings.length > 0 && (
        <div className="space-y-1 rounded-2xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
          <div className="flex items-center gap-1.5 font-bold">
            <ShieldAlert className="h-4 w-4 text-rose-600" />
            Guardrail warning
          </div>
          {cart.guardrail_warnings.map((w, idx) => (
            <p key={idx} className="text-[11px]">
              {w}
            </p>
          ))}
        </div>
      )}

      {cart.requires_high_value_confirm && (
        <div className="flex items-start gap-2 rounded-2xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div>
            <p className="font-bold">High-value order (&gt; ₹2,000)</p>
            <p className="mt-0.5 text-[11px] text-amber-900">
              Genie will require a second explicit confirmation turn before placing
              this order.
            </p>
          </div>
        </div>
      )}

      {cart.over_budget && (
        <div className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
          <div>
            <p className="font-bold">
              Over budget{overBudgetBy > 0 ? ` by ${formatInr(overBudgetBy)}` : ""}
            </p>
            <p className="mt-0.5 text-[11px]">
              {cart.budget_warning ??
                `Total ${formatInr(cart.total)} exceeds your ${formatInr(cart.default_budget)} default budget.`}
            </p>
          </div>
        </div>
      )}

      {/* Items List */}
      <div className="rounded-2xl border border-[var(--color-border-subtle)] bg-white p-4">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h4 className="text-xs font-bold tracking-wide text-stone-500 uppercase">
            Items ({cart.items.reduce((sum, i) => sum + i.quantity, 0)})
          </h4>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClearCart}
              disabled={busy}
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-semibold text-rose-600 transition hover:bg-rose-50 disabled:cursor-not-allowed disabled:opacity-45"
            >
              {clearing ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <Trash2 className="h-3 w-3" />
              )}
              Clear cart
            </button>
            <button
              type="button"
              onClick={onRefresh}
              disabled={busy}
              className="inline-flex items-center gap-1 text-[11px] font-semibold text-stone-500 transition hover:text-orange-600 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <RefreshCw className={`h-3 w-3 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
          </div>
        </div>

        <ul className="divide-y divide-[var(--color-border-subtle)]">
          {cart.items.map((item) => (
            <li key={item.dish_id} className="py-2.5 first:pt-0 last:pb-0">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span
                      className={`inline-block h-2.5 w-2.5 shrink-0 rounded-full border ${
                        item.veg_type === "veg"
                          ? "border-emerald-600 bg-emerald-500"
                          : item.veg_type === "egg"
                            ? "border-amber-600 bg-amber-500"
                            : "border-rose-600 bg-rose-500"
                      }`}
                      title={item.veg_type}
                    />
                    <span className="truncate text-sm font-semibold text-stone-900">
                      {item.dish_name}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px]">
                    <span className="font-mono text-stone-400">{item.dish_id}</span>
                    <span className="rounded bg-stone-100 px-1.5 py-0.5 font-medium text-stone-600">
                      Qty {item.quantity} × {formatInr(item.unit_price)}
                    </span>
                    {item.jain_friendly && (
                      <span className="rounded bg-lime-50 px-1.5 py-0.5 font-semibold text-lime-700">
                        Jain
                      </span>
                    )}
                    {item.allergens.map((alg) => (
                      <span
                        key={alg}
                        className="rounded bg-amber-50 px-1.5 py-0.5 font-medium text-amber-800"
                      >
                        {formatAllergenLabel(alg)}
                      </span>
                    ))}
                  </div>
                  {item.notes && (
                    <p className="mt-1 text-[11px] italic text-stone-500">
                      Note: {item.notes}
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 flex-col items-end gap-1.5">
                  <span className="font-mono text-sm font-bold text-stone-900">
                    {formatInr(item.line_total)}
                  </span>
                  <button
                    type="button"
                    onClick={() => onRemoveItem(item.dish_id)}
                    disabled={busy}
                    title={`Remove ${item.dish_name}`}
                    aria-label={`Remove ${item.dish_name}`}
                    className="inline-flex items-center gap-1 rounded-lg border border-transparent px-1.5 py-0.5 text-[10px] font-semibold text-stone-400 transition hover:border-rose-200 hover:bg-rose-50 hover:text-rose-600 disabled:cursor-not-allowed disabled:opacity-45"
                  >
                    {mutatingDishId === item.dish_id ? (
                      <Loader2 className="h-3 w-3 animate-spin" />
                    ) : (
                      <Trash2 className="h-3 w-3" />
                    )}
                    Remove
                  </button>
                </div>
              </div>
            </li>
          ))}
        </ul>

        {/* Bill Summary */}
        <div className="mt-4 space-y-1.5 border-t border-[var(--color-border-subtle)] pt-3 text-xs">
          <div className="flex justify-between text-stone-600">
            <span>Subtotal</span>
            <span className="font-mono">{formatInr(cart.subtotal)}</span>
          </div>
          <div className="flex justify-between text-stone-600">
            <span>Delivery fee</span>
            <span className="font-mono">{formatInr(cart.delivery_fee)}</span>
          </div>
          <div className="flex justify-between text-stone-600">
            <span>GST tax (5%)</span>
            <span className="font-mono">{formatInr(cart.taxes)}</span>
          </div>
          <div className="flex justify-between border-t border-dashed border-[var(--color-border-subtle)] pt-2 text-sm font-extrabold text-stone-950">
            <span>All-in Total</span>
            <span className="font-mono">{formatInr(cart.total)}</span>
          </div>
          <div className="flex justify-between text-[11px] text-stone-400">
            <span>Default budget</span>
            <span className="font-mono">{formatInr(cart.default_budget)}</span>
          </div>
        </div>
      </div>

      <p className="flex items-start gap-1.5 px-1 text-[11px] text-stone-500">
        <MapPin className="mt-0.5 h-3.5 w-3.5 shrink-0 text-stone-400" />
        <span>Delivering to: {cart.delivery_address}</span>
      </p>
    </div>
  );
}
