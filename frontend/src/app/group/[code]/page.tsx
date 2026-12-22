"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  CheckCircle2,
  Copy,
  Flame,
  Loader2,
  Plus,
  RefreshCw,
  ShieldAlert,
  Star,
  Trash2,
  Users,
  UtensilsCrossed,
} from "lucide-react";
import {
  ApiError,
  addGroupOrderItem,
  deleteGroupOrderItem,
  fetchGroupOrder,
  placeGroupOrder,
} from "@/lib/api";
import { ALLERGENS, DIETS, HIGH_VALUE_THRESHOLD } from "@/lib/constants";
import { formatAllergenLabel, formatInr } from "@/lib/format";
import type { Diet, GroupMenuDish, GroupOrderSummary } from "@/lib/types";

const POLL_INTERVAL_MS = 3000;

function vegDotColor(vegType: string): string {
  if (vegType === "veg") return "bg-emerald-600";
  if (vegType === "egg") return "bg-amber-500";
  return "bg-rose-600";
}

export default function GroupOrderPage() {
  const params = useParams<{ code: string }>();
  const code = String(params?.code ?? "").toUpperCase();

  const [group, setGroup] = useState<GroupOrderSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  // Friend preferences (no login required)
  const [memberName, setMemberName] = useState("");
  const [diet, setDiet] = useState<Diet>("nonveg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [menuQuery, setMenuQuery] = useState("");
  const [vegOnly, setVegOnly] = useState(false);

  const [addingDishId, setAddingDishId] = useState<string | null>(null);
  const [removingItemId, setRemovingItemId] = useState<number | null>(null);
  const [placing, setPlacing] = useState(false);
  const [awaitingHvConfirm, setAwaitingHvConfirm] = useState(false);
  const [copied, setCopied] = useState(false);

  const loadGroup = useCallback(
    async (silent = false) => {
      if (!code) return;
      if (!silent) setLoading(true);
      try {
        const data = await fetchGroupOrder(code);
        setGroup(data);
        setError(null);
      } catch (err) {
        if (!silent) {
          setError(
            err instanceof ApiError
              ? err.message
              : "Could not load this group order.",
          );
        }
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [code],
  );

  useEffect(() => {
    if (!code) return;
    let active = true;
    const initialLoad = async () => {
      try {
        const data = await fetchGroupOrder(code);
        if (!active) return;
        setGroup(data);
        setError(null);
      } catch (err) {
        if (!active) return;
        setError(
          err instanceof ApiError
            ? err.message
            : "Could not load this group order.",
        );
      } finally {
        if (active) setLoading(false);
      }
    };
    void initialLoad();
    return () => {
      active = false;
    };
  }, [code]);

  // 3-second auto-refresh while the group order is OPEN
  useEffect(() => {
    if (!code || group?.status !== "OPEN" || group?.is_expired) return;
    const timer = window.setInterval(() => {
      void loadGroup(true);
    }, POLL_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [code, group?.is_expired, group?.status, loadGroup]);

  const showHvConfirm =
    awaitingHvConfirm && Boolean(group?.requires_high_value_confirm);

  const toggleAllergen = (value: string) => {
    setAllergens((prev) =>
      prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value],
    );
  };

  const filteredMenu = useMemo(() => {
    const items = group?.menu ?? [];
    const q = menuQuery.trim().toLowerCase();
    return items.filter((dish) => {
      if (vegOnly && dish.veg_type !== "veg") return false;
      if (q && !dish.name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [group?.menu, menuQuery, vegOnly]);

  const handleAddDish = async (dish: GroupMenuDish) => {
    setActionError(null);
    setSuccessMsg(null);
    const cleanName = memberName.trim();
    if (!cleanName) {
      setActionError("Enter your name before adding a dish.");
      return;
    }
    setAddingDishId(dish.id);
    try {
      const updated = await addGroupOrderItem(code, {
        member_name: cleanName,
        diet,
        allergens,
        dish_id: dish.id,
        quantity: 1,
      });
      setGroup(updated);
      setSuccessMsg(`Added ${dish.name} for ${cleanName}.`);
      window.setTimeout(() => setSuccessMsg(null), 2500);
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : "Blocked by safety guardrails. Please try another dish.",
      );
    } finally {
      setAddingDishId(null);
    }
  };

  const handleRemoveItem = async (itemId: number) => {
    setActionError(null);
    setRemovingItemId(itemId);
    try {
      const updated = await deleteGroupOrderItem(code, itemId);
      setGroup(updated);
    } catch (err) {
      setActionError(
        err instanceof ApiError ? err.message : "Could not remove item.",
      );
    } finally {
      setRemovingItemId(null);
    }
  };

  const handlePlaceOrder = async () => {
    if (!group) return;
    setActionError(null);
    setSuccessMsg(null);

    if (group.requires_high_value_confirm && !showHvConfirm) {
      setAwaitingHvConfirm(true);
      return;
    }

    setPlacing(true);
    try {
      const res = await placeGroupOrder(
        code,
        group.requires_high_value_confirm,
      );
      setGroup(res.group);
      setAwaitingHvConfirm(false);
      setSuccessMsg(
        `Group order placed! Order ID: ${res.order.order_id}`,
      );
    } catch (err) {
      setActionError(
        err instanceof ApiError
          ? err.message
          : "Could not place the group order.",
      );
    } finally {
      setPlacing(false);
    }
  };

  const handleCopyShareLink = async () => {
    if (typeof window === "undefined") return;
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setActionError("Could not copy link automatically.");
    }
  };

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--color-canvas)]">
        <div className="flex items-center gap-2.5 rounded-2xl border border-[var(--color-border-subtle)] bg-white px-5 py-3 shadow-xs">
          <Loader2 className="h-4 w-4 animate-spin text-orange-600" />
          <span className="text-sm font-semibold text-stone-700">
            Loading group order {code}…
          </span>
        </div>
      </div>
    );
  }

  if (error || !group) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[var(--color-canvas)] p-4">
        <div className="w-full max-w-md rounded-3xl border border-[var(--color-border-subtle)] bg-white p-6 text-center shadow-sm">
          <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-rose-50 text-rose-600">
            <AlertTriangle className="h-5 w-5" />
          </div>
          <h1 className="text-lg font-extrabold text-stone-900">
            Group order not found
          </h1>
          <p className="mt-1 text-xs text-stone-500">
            {error ?? "This link may be invalid or expired."}
          </p>
          <Link
            href="/"
            className="mt-5 inline-flex items-center gap-1.5 rounded-xl bg-orange-600 px-4 py-2 text-xs font-bold text-white transition hover:bg-orange-700"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to Twiggy Genie
          </Link>
        </div>
      </div>
    );
  }

  const isOpen = group.status === "OPEN" && !group.is_expired && group.restaurant.is_open;

  return (
    <div className="min-h-screen bg-[var(--color-canvas)]">
      {/* Header */}
      <header className="sticky top-0 z-20 border-b border-[var(--color-border-subtle)] bg-white/95 backdrop-blur-xs">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <Link
              href="/"
              className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--color-border-subtle)] bg-white text-stone-600 transition hover:bg-stone-50"
              aria-label="Back to Twiggy Genie"
            >
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-orange-600 text-white shadow-sm shadow-orange-600/25">
                <Users className="h-4.5 w-4.5" />
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <h1 className="text-base leading-none font-extrabold tracking-tight text-stone-950">
                    {group.restaurant.name}
                  </h1>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                      group.status === "PLACED"
                        ? "bg-emerald-100 text-emerald-800"
                        : group.is_expired || !group.restaurant.is_open
                          ? "bg-rose-100 text-rose-700"
                          : "bg-orange-100 text-orange-800"
                    }`}
                  >
                    {group.is_expired ? "EXPIRED" : group.status}
                  </span>
                </div>
                <p className="mt-0.5 text-[11px] font-medium text-stone-500">
                  Hosted by {group.host_name} • Code{" "}
                  <span className="font-mono font-bold text-stone-700">
                    {group.code}
                  </span>{" "}
                  • {group.restaurant.cuisine}
                </p>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void loadGroup(true)}
              className="inline-flex items-center gap-1.5 rounded-xl border border-[var(--color-border-subtle)] bg-white px-3 py-1.5 text-xs font-semibold text-stone-700 transition hover:bg-stone-50"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              Refresh
            </button>
            <button
              type="button"
              onClick={() => void handleCopyShareLink()}
              className="inline-flex items-center gap-1.5 rounded-xl border border-orange-200 bg-orange-50 px-3 py-1.5 text-xs font-bold text-orange-700 transition hover:bg-orange-100"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-600" />
                  Link Copied
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  Copy Invite Link
                </>
              )}
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto grid max-w-7xl gap-5 px-4 py-5 sm:px-6 lg:grid-cols-12">
        {/* Left: Friend Preferences + Menu */}
        <section className="space-y-4 lg:col-span-7">
          {group.status === "PLACED" && group.order_id && (
            <div className="rounded-2xl border border-emerald-200 bg-emerald-50 p-4">
              <div className="flex items-start gap-2.5">
                <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-600" />
                <div>
                  <p className="text-sm font-extrabold text-emerald-950">
                    Group order placed!
                  </p>
                  <p className="mt-0.5 text-xs text-emerald-800">
                    Order ID{" "}
                    <span className="font-mono font-bold">{group.order_id}</span>{" "}
                    {group.order_status ? `(${group.order_status})` : ""} • Total{" "}
                    <span className="font-mono font-bold">
                      {formatInr(group.total)}
                    </span>
                  </p>
                </div>
              </div>
            </div>
          )}

          {!group.restaurant.is_open && group.status === "OPEN" && (
            <div className="rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-semibold text-rose-700">
              This restaurant is currently closed. New items cannot be added.
            </div>
          )}

          {actionError && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-2xl border border-rose-200 bg-rose-50 px-4 py-3 text-xs font-semibold text-rose-800"
            >
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-600" />
              <span>{actionError}</span>
            </div>
          )}

          {successMsg && (
            <div className="flex items-center gap-2 rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-xs font-semibold text-emerald-800">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
              <span>{successMsg}</span>
            </div>
          )}

          {/* Friend Profile Card */}
          {isOpen && (
            <div className="rounded-3xl border border-[var(--color-border-subtle)] bg-white p-5 shadow-xs">
              <h2 className="text-sm font-extrabold text-stone-900">
                1. Your details &amp; safety preferences
              </h2>
              <p className="mt-0.5 text-[11px] text-stone-500">
                No login needed. Our server enforces your diet and allergens on every dish you add.
              </p>

              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-stone-700">
                    Your name *
                  </span>
                  <input
                    type="text"
                    value={memberName}
                    onChange={(e) => setMemberName(e.target.value)}
                    placeholder="e.g. Priya"
                    maxLength={60}
                    className="w-full rounded-xl border border-[var(--color-border-subtle)] px-3.5 py-2 text-sm text-stone-900 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
                  />
                </label>

                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-stone-700">
                    Diet
                  </span>
                  <select
                    value={diet}
                    onChange={(e) => setDiet(e.target.value as Diet)}
                    className="w-full rounded-xl border border-[var(--color-border-subtle)] bg-white px-3.5 py-2 text-sm text-stone-900 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
                  >
                    {DIETS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label} — {option.description}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              <div className="mt-3 space-y-1.5">
                <span className="text-xs font-semibold text-stone-700">
                  Allergens to block (optional)
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {ALLERGENS.map((item) => {
                    const checked = allergens.includes(item.value);
                    return (
                      <button
                        key={item.value}
                        type="button"
                        onClick={() => toggleAllergen(item.value)}
                        className={`rounded-full border px-3 py-1 text-[11px] font-semibold transition ${
                          checked
                            ? "border-rose-300 bg-rose-50 text-rose-800"
                            : "border-[var(--color-border-subtle)] bg-white text-stone-600 hover:border-stone-300"
                        }`}
                      >
                        {checked ? `No ${item.label}` : item.label}
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}

          {/* Menu Card */}
          <div className="rounded-3xl border border-[var(--color-border-subtle)] bg-white p-5 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-sm font-extrabold text-stone-900">
                  {isOpen ? "2. Add dishes from the menu" : "Restaurant menu"}
                </h2>
                <p className="text-[11px] text-stone-500">
                  {group.menu.length} dishes • {group.restaurant.open_hours} •{" "}
                  <span className="inline-flex items-center gap-0.5">
                    <Star className="h-3 w-3 fill-amber-400 text-amber-400" />
                    {group.restaurant.rating.toFixed(1)}
                  </span>
                </p>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="text"
                  value={menuQuery}
                  onChange={(e) => setMenuQuery(e.target.value)}
                  placeholder="Search dishes…"
                  className="w-40 rounded-xl border border-[var(--color-border-subtle)] px-3 py-1.5 text-xs text-stone-800 outline-none focus:border-orange-500"
                />
                <button
                  type="button"
                  onClick={() => setVegOnly((v) => !v)}
                  className={`rounded-xl border px-2.5 py-1.5 text-xs font-bold transition ${
                    vegOnly
                      ? "border-emerald-300 bg-emerald-50 text-emerald-800"
                      : "border-[var(--color-border-subtle)] bg-white text-stone-600 hover:bg-stone-50"
                  }`}
                >
                  Veg only
                </button>
              </div>
            </div>

            <div className="mt-4 divide-y divide-[var(--color-border-subtle)]">
              {filteredMenu.length === 0 ? (
                <div className="py-8 text-center text-xs text-stone-500">
                  No dishes match your filter.
                </div>
              ) : (
                filteredMenu.map((dish) => {
                  const busy = addingDishId === dish.id;
                  return (
                    <div
                      key={dish.id}
                      className="flex items-center justify-between gap-3 py-3"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`h-2 w-2 shrink-0 rounded-full ${vegDotColor(dish.veg_type)}`}
                            title={dish.veg_type}
                          />
                          <span className="truncate text-sm font-bold text-stone-900">
                            {dish.name}
                          </span>
                          {dish.jain_friendly && (
                            <span className="rounded-full bg-lime-100 px-2 py-0.5 text-[10px] font-bold text-lime-800">
                              Jain
                            </span>
                          )}
                          {dish.spice_level > 0 && (
                            <span className="inline-flex items-center gap-0.5 rounded-full bg-orange-50 px-1.5 py-0.5 text-[10px] font-semibold text-orange-700">
                              <Flame className="h-2.5 w-2.5" />
                              {dish.spice_level}
                            </span>
                          )}
                        </div>
                        <div className="mt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-stone-500">
                          <span className="font-mono font-bold text-stone-800">
                            {formatInr(dish.price)}
                          </span>
                          <span>• {dish.prep_minutes} min</span>
                          {dish.allergens.length > 0 && (
                            <span className="text-rose-600">
                              • Contains:{" "}
                              {dish.allergens.map(formatAllergenLabel).join(", ")}
                            </span>
                          )}
                        </div>
                      </div>

                      {isOpen && (
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void handleAddDish(dish)}
                          className="inline-flex shrink-0 items-center gap-1 rounded-xl border border-orange-200 bg-orange-50 px-3 py-1.5 text-xs font-bold text-orange-700 transition hover:bg-orange-600 hover:text-white disabled:opacity-60"
                        >
                          {busy ? (
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                          ) : (
                            <Plus className="h-3.5 w-3.5" />
                          )}
                          Add
                        </button>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </section>

        {/* Right: Live Group Basket, Per-Member Split & Host Place Order */}
        <aside className="space-y-4 lg:col-span-5">
          <div className="sticky top-20 rounded-3xl border border-[var(--color-border-subtle)] bg-white p-5 shadow-xs">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <UtensilsCrossed className="h-4 w-4 text-orange-600" />
                <h2 className="text-sm font-extrabold text-stone-900">
                  Live Group Basket
                </h2>
              </div>
              <span className="rounded-full bg-[var(--color-surface-muted)] px-2.5 py-0.5 font-mono text-[11px] font-bold text-stone-700">
                {group.member_count} member{group.member_count === 1 ? "" : "s"} •{" "}
                {group.item_count} item{group.item_count === 1 ? "" : "s"}
              </span>
            </div>

            {group.members.length === 0 ? (
              <div className="mt-4 rounded-2xl border border-dashed border-[var(--color-border-subtle)] bg-[var(--color-canvas)] p-6 text-center text-xs text-stone-500">
                No items added yet. Share the link and add the first dish!
              </div>
            ) : (
              <div className="mt-4 space-y-3">
                {group.members.map((member) => (
                  <div
                    key={member.member_name}
                    className="rounded-2xl border border-[var(--color-border-subtle)] bg-[var(--color-canvas)] p-3.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className="text-xs font-extrabold text-stone-900">
                          {member.member_name}
                        </span>
                        <span className="rounded-full bg-white px-2 py-0.5 text-[10px] font-bold uppercase text-stone-600 border border-[var(--color-border-subtle)]">
                          {member.diet}
                        </span>
                        {member.allergens.length > 0 && (
                          <span className="rounded-full bg-rose-50 px-2 py-0.5 text-[10px] font-semibold text-rose-700 border border-rose-200">
                            No {member.allergens.map(formatAllergenLabel).join(", ")}
                          </span>
                        )}
                      </div>
                      <span className="font-mono text-xs font-extrabold text-stone-900">
                        {formatInr(member.total)}
                      </span>
                    </div>

                    <ul className="mt-2 space-y-1.5">
                      {member.items.map((item) => (
                        <li
                          key={item.id}
                          className="flex items-center justify-between gap-2 text-xs text-stone-700"
                        >
                          <span className="min-w-0 truncate">
                            {item.quantity}× {item.dish_name}
                          </span>
                          <div className="flex shrink-0 items-center gap-2">
                            <span className="font-mono font-semibold text-stone-800">
                              {formatInr(item.line_total)}
                            </span>
                            {isOpen && (
                              <button
                                type="button"
                                disabled={removingItemId === item.id}
                                onClick={() => void handleRemoveItem(item.id)}
                                aria-label={`Remove ${item.dish_name}`}
                                className="rounded-md p-1 text-stone-400 transition hover:bg-rose-50 hover:text-rose-600 disabled:opacity-50"
                              >
                                {removingItemId === item.id ? (
                                  <Loader2 className="h-3 w-3 animate-spin" />
                                ) : (
                                  <Trash2 className="h-3 w-3" />
                                )}
                              </button>
                            )}
                          </div>
                        </li>
                      ))}
                    </ul>

                    <p className="mt-2 border-t border-[var(--color-border-subtle)] pt-1.5 font-mono text-[10px] text-stone-500">
                      Split: {formatInr(member.subtotal)} food +{" "}
                      {formatInr(member.delivery_share)} delivery +{" "}
                      {formatInr(member.tax_share)} tax
                    </p>
                  </div>
                ))}
              </div>
            )}

            {/* Combined Totals */}
            <div className="mt-4 space-y-1.5 border-t border-[var(--color-border-subtle)] pt-4 text-xs">
              <div className="flex justify-between text-stone-600">
                <span>Combined subtotal</span>
                <span className="font-mono font-semibold text-stone-900">
                  {formatInr(group.subtotal)}
                </span>
              </div>
              <div className="flex justify-between text-stone-600">
                <span>Delivery fee (split evenly)</span>
                <span className="font-mono font-semibold text-stone-900">
                  {formatInr(group.delivery_fee)}
                </span>
              </div>
              <div className="flex justify-between text-stone-600">
                <span>Taxes (5%, proportional)</span>
                <span className="font-mono font-semibold text-stone-900">
                  {formatInr(group.taxes)}
                </span>
              </div>
              <div className="flex justify-between border-t border-[var(--color-border-subtle)] pt-2 text-sm font-extrabold text-stone-950">
                <span>Grand total</span>
                <span className="font-mono">{formatInr(group.total)}</span>
              </div>
            </div>

            {group.requires_high_value_confirm && group.status === "OPEN" && (
              <div className="mt-3 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2.5 text-[11px] font-semibold text-amber-900">
                High-value order: total exceeds {formatInr(HIGH_VALUE_THRESHOLD)}.
                Host must confirm twice before placing.
              </div>
            )}

            {/* Host-ONLY Place Group Order Button */}
            {group.is_host && isOpen && (
              <div className="mt-4 space-y-2">
                {showHvConfirm && (
                  <div className="rounded-xl border border-amber-400 bg-amber-100/80 p-3 text-xs font-semibold text-amber-950">
                    Confirm high-value group order of{" "}
                    <span className="font-mono font-extrabold">
                      {formatInr(group.total)}
                    </span>
                    ? Click below to place it now.
                  </div>
                )}
                <button
                  type="button"
                  disabled={placing || group.item_count === 0}
                  onClick={() => void handlePlaceOrder()}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-orange-600 px-4 py-2.5 text-sm font-extrabold text-white shadow-sm shadow-orange-600/20 transition hover:bg-orange-700 disabled:opacity-50"
                >
                  {placing && <Loader2 className="h-4 w-4 animate-spin" />}
                  {showHvConfirm
                    ? `Confirm & Place (${formatInr(group.total)})`
                    : `Place Group Order (${formatInr(group.total)})`}
                </button>
                {showHvConfirm && (
                  <button
                    type="button"
                    onClick={() => setAwaitingHvConfirm(false)}
                    className="w-full rounded-xl border border-[var(--color-border-subtle)] px-4 py-1.5 text-xs font-semibold text-stone-600 hover:bg-stone-50"
                  >
                    Cancel confirmation
                  </button>
                )}
              </div>
            )}

            {!group.is_host && group.status === "OPEN" && (
              <p className="mt-4 rounded-xl bg-[var(--color-surface-muted)] px-3 py-2 text-center text-[11px] font-medium text-stone-600">
                Only the host ({group.host_name}) can place the final group order.
                Totals refresh automatically every 3s.
              </p>
            )}

            {group.status === "PLACED" && (
              <Link
                href="/"
                className="mt-4 inline-flex w-full items-center justify-center gap-1.5 rounded-xl bg-stone-900 px-4 py-2.5 text-xs font-bold text-white transition hover:bg-stone-800"
              >
                Back to Twiggy Genie
              </Link>
            )}
          </div>
        </aside>
      </main>
    </div>
  );
}
