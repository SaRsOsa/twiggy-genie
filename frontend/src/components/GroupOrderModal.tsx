"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  Check,
  Copy,
  ExternalLink,
  Loader2,
  Star,
  Store,
  Users,
  X,
} from "lucide-react";
import { ApiError, createGroupOrder, fetchRestaurants } from "@/lib/api";
import type { GroupOrderSummary, PublicRestaurant } from "@/lib/types";

interface GroupOrderModalProps {
  token: string;
  city: string;
  defaultRestaurantId?: string | null;
  onClose: () => void;
}

export function GroupOrderModal({
  token,
  city,
  defaultRestaurantId,
  onClose,
}: GroupOrderModalProps) {
  const [restaurants, setRestaurants] = useState<PublicRestaurant[]>([]);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState<string>(defaultRestaurantId ?? "");
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [createdGroup, setCreatedGroup] = useState<GroupOrderSummary | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    let active = true;
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchRestaurants({ city, openOnly: true, limit: 50 }, token);
        if (!active) return;
        setRestaurants(res.restaurants);
        if (defaultRestaurantId && res.restaurants.some((r) => r.id === defaultRestaurantId)) {
          setSelectedId(defaultRestaurantId);
        } else if (res.restaurants[0]) {
          setSelectedId(res.restaurants[0].id);
        }
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "Could not load open restaurants.",
        );
      } finally {
        if (active) setLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [city, defaultRestaurantId, token]);

  const handleCreate = async () => {
    if (!selectedId) {
      setError("Please select an open restaurant first.");
      return;
    }
    setCreating(true);
    setError(null);
    try {
      const group = await createGroupOrder(selectedId, token);
      setCreatedGroup(group);
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not create group order.",
      );
    } finally {
      setCreating(false);
    }
  };

  const shareUrl =
    createdGroup && typeof window !== "undefined"
      ? `${window.location.origin}${createdGroup.share_path}`
      : createdGroup?.share_path ?? "";

  const handleCopy = async () => {
    if (!shareUrl) return;
    try {
      await navigator.clipboard.writeText(shareUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("Could not copy automatically — please copy the link manually.");
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/45 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="group-order-modal-title"
    >
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-3xl border border-[var(--color-border-subtle)] bg-white p-6 shadow-2xl">
        <div className="mb-5 flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-orange-100 text-orange-700">
              <Users className="h-4.5 w-4.5" />
            </div>
            <div>
              <h2
                id="group-order-modal-title"
                className="text-lg font-extrabold tracking-tight text-stone-900"
              >
                Start a Group Order
              </h2>
              <p className="text-xs text-stone-500">
                Share one link — friends pick dishes with their own diet &amp; allergen checks.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close group order dialog"
            className="rounded-lg p-1.5 text-stone-400 transition hover:bg-stone-100 hover:text-stone-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {error && (
          <div
            role="alert"
            className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs font-medium text-rose-700"
          >
            {error}
          </div>
        )}

        {createdGroup ? (
          <div className="space-y-4">
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4">
              <p className="text-xs font-bold uppercase tracking-wide text-emerald-800">
                Group order link ready
              </p>
              <p className="mt-1 text-sm font-extrabold text-stone-900">
                {createdGroup.restaurant.name}
              </p>
              <p className="text-xs text-stone-600">
                {createdGroup.restaurant.cuisine} • {createdGroup.restaurant.city} • Code{" "}
                <span className="font-mono font-bold text-stone-900">
                  {createdGroup.code}
                </span>
              </p>
            </div>

            <div className="space-y-1.5">
              <span className="text-xs font-semibold text-stone-700">
                Shareable link (no login required for friends)
              </span>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  readOnly
                  value={shareUrl}
                  className="flex-1 rounded-xl border border-[var(--color-border-subtle)] bg-[var(--color-canvas)] px-3 py-2 font-mono text-xs text-stone-800 outline-none"
                />
                <button
                  type="button"
                  onClick={() => void handleCopy()}
                  className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border border-[var(--color-border-subtle)] bg-white px-3 py-2 text-xs font-bold text-stone-700 transition hover:border-orange-300 hover:text-orange-700"
                >
                  {copied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                      Copied
                    </>
                  ) : (
                    <>
                      <Copy className="h-3.5 w-3.5" />
                      Copy
                    </>
                  )}
                </button>
              </div>
            </div>

            <div className="flex items-center justify-end gap-2.5 border-t border-[var(--color-border-subtle)] pt-4">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-[var(--color-border-subtle)] px-4 py-2 text-xs font-semibold text-stone-600 transition hover:bg-stone-50"
              >
                Done
              </button>
              <Link
                href={createdGroup.share_path}
                onClick={onClose}
                className="inline-flex items-center gap-1.5 rounded-xl bg-orange-600 px-4 py-2 text-xs font-bold text-white transition hover:bg-orange-700"
              >
                Open Group Order
                <ExternalLink className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>
        ) : (
          <div className="space-y-4">
            {loading ? (
              <div className="flex items-center justify-center gap-2 rounded-2xl border border-[var(--color-border-subtle)] bg-[var(--color-canvas)] py-10 text-xs font-semibold text-stone-600">
                <Loader2 className="h-4 w-4 animate-spin text-orange-600" />
                Loading open restaurants in {city}…
              </div>
            ) : restaurants.length === 0 ? (
              <div className="rounded-2xl border border-[var(--color-border-subtle)] bg-[var(--color-canvas)] p-6 text-center text-xs text-stone-600">
                No open restaurants found in {city} right now.
              </div>
            ) : (
              <div className="space-y-2">
                <span className="flex items-center gap-1.5 text-xs font-semibold text-stone-700">
                  <Store className="h-3.5 w-3.5 text-orange-500" />
                  Pick an open restaurant in {city}
                </span>
                <div className="nice-scroll max-h-64 space-y-1.5 overflow-y-auto pr-1">
                  {restaurants.map((rest) => {
                    const selected = rest.id === selectedId;
                    const isCartRest = rest.id === defaultRestaurantId;
                    return (
                      <button
                        key={rest.id}
                        type="button"
                        onClick={() => setSelectedId(rest.id)}
                        className={`flex w-full items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-left transition ${
                          selected
                            ? "border-orange-500 bg-orange-50 text-orange-950"
                            : "border-[var(--color-border-subtle)] bg-white text-stone-800 hover:border-stone-300"
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="truncate text-xs font-bold">
                              {rest.name}
                            </span>
                            {isCartRest && (
                              <span className="shrink-0 rounded-full bg-orange-600/10 px-2 py-0.5 text-[10px] font-bold text-orange-700">
                                Current cart
                              </span>
                            )}
                          </div>
                          <p className="truncate text-[11px] text-stone-500">
                            {rest.cuisine} • {rest.open_hours}
                          </p>
                        </div>
                        <span className="inline-flex shrink-0 items-center gap-0.5 rounded-full bg-stone-100 px-2 py-0.5 font-mono text-[11px] font-semibold text-stone-700">
                          <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                          {rest.rating.toFixed(1)}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="flex items-center justify-end gap-2.5 border-t border-[var(--color-border-subtle)] pt-4">
              <button
                type="button"
                onClick={onClose}
                className="rounded-xl border border-[var(--color-border-subtle)] px-4 py-2 text-xs font-semibold text-stone-600 transition hover:bg-stone-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={loading || creating || !selectedId}
                onClick={() => void handleCreate()}
                className="inline-flex items-center gap-1.5 rounded-xl bg-orange-600 px-4 py-2 text-xs font-bold text-white transition hover:bg-orange-700 disabled:opacity-60"
              >
                {creating && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                Create Share Link
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
