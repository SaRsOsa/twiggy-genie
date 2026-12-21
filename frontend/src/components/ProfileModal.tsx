"use client";

import { useState, type FormEvent } from "react";
import { Loader2, ShieldAlert, X } from "lucide-react";
import { ApiError, updateProfile } from "@/lib/api";
import { ALLERGENS, CITIES, DIETS } from "@/lib/constants";
import type { City, Diet, UserProfile } from "@/lib/types";

interface ProfileModalProps {
  user: UserProfile;
  token: string;
  onClose: () => void;
  onSaved: (updated: UserProfile) => void;
}

export function ProfileModal({
  user,
  token,
  onClose,
  onSaved,
}: ProfileModalProps) {
  const [name, setName] = useState(user.name);
  const [city, setCity] = useState<string>(user.city);
  const [address, setAddress] = useState(user.address);
  const [diet, setDiet] = useState<Diet>(user.diet);
  const [allergens, setAllergens] = useState<string[]>(user.allergens);
  const [defaultBudget, setDefaultBudget] = useState(user.default_budget);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleCityChange = (nextCity: string) => {
    setCity(nextCity);
    const match = CITIES.find((c) => c.value === (nextCity as City));
    if (match) {
      setAddress(match.defaultAddress);
    }
  };

  const toggleAllergen = (value: string) => {
    setAllergens((prev) =>
      prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value],
    );
  };

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setSaving(true);
    try {
      const updated = await updateProfile(
        {
          name: name.trim(),
          city,
          address: address.trim(),
          diet,
          allergens,
          default_budget: Math.max(0, Number(defaultBudget) || 0),
        },
        token,
      );
      onSaved(updated);
      onClose();
    } catch (err) {
      setError(
        err instanceof ApiError ? err.message : "Could not save profile changes.",
      );
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-stone-950/45 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="profile-modal-title"
    >
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-3xl border border-[var(--color-border-subtle)] bg-white p-6 shadow-2xl">
        <div className="mb-5 flex items-start justify-between gap-3">
          <div>
            <h2
              id="profile-modal-title"
              className="text-lg font-extrabold tracking-tight text-stone-900"
            >
              Edit Profile &amp; Guardrails
            </h2>
            <p className="mt-0.5 text-xs text-stone-500">
              Updates take effect immediately on every MCP tool call.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close profile dialog"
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

        <form onSubmit={handleSave} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block space-y-1">
              <span className="text-xs font-semibold text-stone-700">Name</span>
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="w-full rounded-xl border border-[var(--color-border-subtle)] px-3.5 py-2 text-sm text-stone-900 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
              />
            </label>
            <label className="block space-y-1">
              <span className="text-xs font-semibold text-stone-700">
                Default budget (₹)
              </span>
              <input
                type="number"
                min={0}
                step={50}
                value={defaultBudget}
                onChange={(e) => setDefaultBudget(Number(e.target.value))}
                className="w-full rounded-xl border border-[var(--color-border-subtle)] px-3.5 py-2 text-sm text-stone-900 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
              />
            </label>
          </div>

          <label className="block space-y-1">
            <span className="text-xs font-semibold text-stone-700">City</span>
            <select
              value={city}
              onChange={(e) => handleCityChange(e.target.value)}
              className="w-full rounded-xl border border-[var(--color-border-subtle)] bg-white px-3.5 py-2 text-sm text-stone-900 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
            >
              {CITIES.map((c) => (
                <option key={c.value} value={c.value}>
                  {c.value}
                </option>
              ))}
            </select>
          </label>

          <label className="block space-y-1">
            <span className="text-xs font-semibold text-stone-700">
              Delivery address
            </span>
            <input
              type="text"
              required
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              className="w-full rounded-xl border border-[var(--color-border-subtle)] px-3.5 py-2 text-sm text-stone-900 outline-none focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
            />
          </label>

          <div className="space-y-1.5">
            <span className="text-xs font-semibold text-stone-700">
              Dietary preference
            </span>
            <div className="grid grid-cols-2 gap-2">
              {DIETS.map((option) => {
                const active = diet === option.value;
                return (
                  <button
                    key={option.value}
                    type="button"
                    onClick={() => setDiet(option.value)}
                    className={`rounded-xl border p-2.5 text-left transition ${
                      active
                        ? "border-orange-500 bg-orange-50 text-orange-900"
                        : "border-[var(--color-border-subtle)] bg-white text-stone-700 hover:border-stone-300"
                    }`}
                  >
                    <div className="flex items-center gap-2 text-xs font-bold">
                      <span className={`h-2 w-2 rounded-full ${option.dotClass}`} />
                      {option.label}
                    </div>
                    <p className="mt-0.5 text-[11px] text-stone-500">
                      {option.description}
                    </p>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-1.5">
            <span className="flex items-center gap-1.5 text-xs font-semibold text-stone-700">
              <ShieldAlert className="h-3.5 w-3.5 text-rose-500" />
              Allergens to strictly avoid (7 dataset allergens)
            </span>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {ALLERGENS.map((item) => {
                const checked = allergens.includes(item.value);
                return (
                  <label
                    key={item.value}
                    className={`flex cursor-pointer items-center gap-2 rounded-xl border px-3 py-2 text-xs font-semibold transition ${
                      checked
                        ? "border-rose-300 bg-rose-50 text-rose-800"
                        : "border-[var(--color-border-subtle)] bg-white text-stone-600 hover:border-stone-300"
                    }`}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleAllergen(item.value)}
                      className="h-3.5 w-3.5 accent-rose-600"
                    />
                    {item.label}
                  </label>
                );
              })}
            </div>
          </div>

          <div className="flex items-center justify-end gap-2.5 border-t border-[var(--color-border-subtle)] pt-4">
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl border border-[var(--color-border-subtle)] px-4 py-2 text-xs font-semibold text-stone-600 transition hover:bg-stone-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="inline-flex items-center gap-1.5 rounded-xl bg-orange-600 px-4 py-2 text-xs font-bold text-white transition hover:bg-orange-700 disabled:opacity-60"
            >
              {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              Save changes
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
