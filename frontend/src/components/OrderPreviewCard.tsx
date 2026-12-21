"use client";

import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  MapPin,
  ShieldAlert,
} from "lucide-react";
import { formatInr } from "@/lib/format";
import type { OrderPreview, PendingConfirmation } from "@/lib/types";

interface OrderPreviewCardProps {
  pending: PendingConfirmation;
  preview: OrderPreview | null;
  disabled: boolean;
  onConfirm: (isSecondStep: boolean) => void;
  onCancel: () => void;
}

export function OrderPreviewCard({
  pending,
  preview,
  disabled,
  onConfirm,
  onCancel,
}: OrderPreviewCardProps) {
  const isHighValue = Boolean(
    pending.requires_high_value_confirm || preview?.requires_high_value_confirm,
  );
  const awaitingSecond = Boolean(pending.awaiting_second_confirm);
  const total = preview?.total ?? pending.total;
  const overBudget = Boolean(preview?.over_budget);
  const overBudgetBy =
    preview?.over_budget_by && preview.over_budget_by > 0
      ? preview.over_budget_by
      : preview && preview.default_budget > 0 && preview.total > preview.default_budget
        ? preview.total - preview.default_budget
        : 0;

  const containerClass = isHighValue
    ? "border-amber-300 bg-gradient-to-b from-amber-50/90 to-white"
    : "border-orange-200 bg-gradient-to-b from-orange-50/60 to-white";

  return (
    <div
      className={`rounded-2xl border p-4 shadow-sm ${containerClass}`}
      aria-live="polite"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex items-center gap-2">
            {isHighValue ? (
              <ShieldAlert className="h-4 w-4 text-amber-600" />
            ) : (
              <CheckCircle2 className="h-4 w-4 text-orange-600" />
            )}
            <span className="text-sm font-bold text-stone-900">
              {isHighValue
                ? awaitingSecond
                  ? "Final High-Value Confirmation"
                  : "High-Value Order Preview (> ₹2,000)"
                : "Order Preview Ready"}
            </span>
          </div>
          <p className="mt-0.5 font-mono text-[11px] text-stone-500">
            {pending.confirmation_id}
            {preview?.restaurant ? ` · ${preview.restaurant.name}` : ""}
          </p>
        </div>
        <span
          className={`rounded-full px-2.5 py-1 font-mono text-xs font-bold ${
            isHighValue
              ? "bg-amber-200/80 text-amber-950"
              : "bg-orange-100 text-orange-800"
          }`}
        >
          {formatInr(total)}
        </span>
      </div>

      {isHighValue && (
        <div className="mt-3 rounded-xl border border-amber-300 bg-amber-100/80 px-3 py-2 text-xs text-amber-950">
          <p className="font-semibold">
            {awaitingSecond
              ? "Step 2 of 2: First confirmation recorded."
              : "Step 1 of 2: Extra confirmation required for orders above ₹2,000."}
          </p>
          <p className="mt-0.5 text-[11px] text-amber-900">
            {awaitingSecond
              ? `Click below to explicitly confirm charging ${formatInr(total)} and place your order.`
              : `Orders above ₹2,000 require two explicit confirmation turns before placement.`}
          </p>
        </div>
      )}

      {preview && (
        <div className="mt-3 space-y-2.5 text-xs">
          <ul className="space-y-1 rounded-xl border border-stone-200/70 bg-white/90 p-2.5">
            {preview.items.map((item) => (
              <li
                key={item.dish_id}
                className="flex items-center justify-between gap-2 text-stone-700"
              >
                <span className="truncate">
                  <span className="font-semibold text-stone-900">
                    {item.quantity}×
                  </span>{" "}
                  {item.dish_name}
                </span>
                <span className="shrink-0 font-mono text-stone-900">
                  {formatInr(item.line_total)}
                </span>
              </li>
            ))}
          </ul>

          <div className="grid grid-cols-2 gap-x-4 gap-y-1 px-1 text-[11px] text-stone-600">
            <span>Subtotal</span>
            <span className="text-right font-mono">{formatInr(preview.subtotal)}</span>
            <span>Delivery fee</span>
            <span className="text-right font-mono">
              {formatInr(preview.delivery_fee)}
            </span>
            <span>Tax (5%)</span>
            <span className="text-right font-mono">{formatInr(preview.taxes)}</span>
            <span className="border-t border-stone-200 pt-1 font-bold text-stone-900">
              All-in Total
            </span>
            <span className="border-t border-stone-200 pt-1 text-right font-mono font-bold text-stone-900">
              {formatInr(preview.total)}
            </span>
          </div>

          <div className="flex flex-wrap gap-x-4 gap-y-1 px-1 text-[11px] text-stone-500">
            <span className="inline-flex items-center gap-1">
              <Clock className="h-3.5 w-3.5 text-stone-400" />
              ETA ~{preview.eta_minutes} min
            </span>
            <span className="inline-flex items-center gap-1">
              <MapPin className="h-3.5 w-3.5 text-stone-400" />
              {preview.delivery_address}
            </span>
          </div>

          {overBudget && (
            <div className="flex items-start gap-2 rounded-xl border border-rose-200 bg-rose-50 px-3 py-2 text-[11px] text-rose-800">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-rose-600" />
              <span>
                Over your {formatInr(preview.default_budget)} budget
                {overBudgetBy > 0 ? ` by ${formatInr(overBudgetBy)}` : ""}.{" "}
                {preview.budget_warning ?? ""}
              </span>
            </div>
          )}
        </div>
      )}

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={disabled}
          onClick={() => onConfirm(awaitingSecond)}
          className={`inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl px-4 py-2.5 text-xs font-bold text-white shadow-xs transition disabled:opacity-60 ${
            isHighValue
              ? "bg-amber-600 hover:bg-amber-700"
              : "bg-orange-600 hover:bg-orange-700"
          }`}
        >
          {disabled && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          {isHighValue
            ? awaitingSecond
              ? `Final Confirm & Place ${formatInr(total)}`
              : `Confirm Step 1 (${formatInr(total)})`
            : `Confirm Order (${formatInr(total)})`}
        </button>
        <button
          type="button"
          disabled={disabled}
          onClick={onCancel}
          className="rounded-xl border border-stone-200 bg-white px-3.5 py-2.5 text-xs font-semibold text-stone-600 transition hover:bg-stone-50 disabled:opacity-60"
        >
          Modify
        </button>
      </div>
    </div>
  );
}
