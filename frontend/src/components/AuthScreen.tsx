"use client";

import { useState, type FormEvent } from "react";
import {
  CheckCircle2,
  Loader2,
  Mic,
  ShieldCheck,
  Sparkles,
  UtensilsCrossed,
  Zap,
} from "lucide-react";
import { ApiError, loginUser, signupUser } from "@/lib/api";
import { ALLERGENS, CITIES, DIETS } from "@/lib/constants";
import type { AuthResponse, City, Diet } from "@/lib/types";

interface AuthScreenProps {
  onAuthenticated: (auth: AuthResponse) => void;
}

export function AuthScreen({ onAuthenticated }: AuthScreenProps) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [city, setCity] = useState<City>("Bengaluru");
  const [address, setAddress] = useState(
    CITIES[0]?.defaultAddress ?? "MG Road, Bengaluru, Karnataka",
  );
  const [diet, setDiet] = useState<Diet>("veg");
  const [allergens, setAllergens] = useState<string[]>(["peanut"]);
  const [budget, setBudget] = useState(500);
  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleCityChange = (nextCity: City) => {
    setCity(nextCity);
    const match = CITIES.find((c) => c.value === nextCity);
    if (match) {
      setAddress(match.defaultAddress);
    }
  };

  const toggleAllergen = (value: string) => {
    setAllergens((prev) =>
      prev.includes(value) ? prev.filter((a) => a !== value) : [...prev, value],
    );
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (mode === "login") {
        const res = await loginUser({ email: email.trim(), password });
        onAuthenticated(res);
      } else {
        const res = await signupUser({
          email: email.trim(),
          password,
          name: name.trim() || "Foodie",
          city,
          address: address.trim() || undefined,
          diet,
          allergens,
          default_budget: Math.max(0, Number(budget) || 0),
        });
        onAuthenticated(res);
      }
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Unable to reach the Twiggy Genie backend.",
      );
    } finally {
      setLoading(false);
    }
  };

  const handleDemoSignup = async () => {
    setError(null);
    setDemoLoading(true);
    try {
      const slug = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
      const res = await signupUser({
        email: `guest-${slug}@twiggy.demo`,
        password: `demo-${slug}`,
        name: "Guest Foodie",
        city,
        address:
          CITIES.find((c) => c.value === city)?.defaultAddress ??
          "MG Road, Bengaluru, Karnataka",
        diet: "veg",
        allergens: ["peanut"],
        default_budget: 500,
      });
      onAuthenticated(res);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not create a demo profile. Is the backend running?",
      );
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[var(--color-canvas)] px-4 py-10">
      <div className="grid w-full max-w-5xl overflow-hidden rounded-3xl border border-[var(--color-border-subtle)] bg-white shadow-[0_24px_60px_-24px_rgba(28,25,23,0.18)] lg:grid-cols-12">
        {/* Brand & Value Hero */}
        <div className="relative flex flex-col justify-between bg-gradient-to-br from-stone-950 via-stone-900 to-orange-950 p-8 text-white lg:col-span-5 lg:p-10">
          <div className="space-y-6">
            <div className="inline-flex items-center gap-2.5">
              <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-orange-500 text-white shadow-lg shadow-orange-500/30">
                <UtensilsCrossed className="h-5 w-5" />
              </div>
              <div>
                <span className="text-lg font-extrabold tracking-tight">
                  Twiggy <span className="text-orange-400">Genie</span>
                </span>
                <p className="text-[11px] font-medium tracking-wide text-stone-400 uppercase">
                  MCP-Powered Ordering
                </p>
              </div>
            </div>

            <div className="space-y-3 pt-2">
              <h1 className="text-3xl leading-tight font-extrabold tracking-tight text-white">
                Order smarter in English or Hinglish.
              </h1>
              <p className="text-sm leading-relaxed text-stone-300">
                Chat naturally, watch live MCP tool calls, and relax—every diet,
                allergen, budget, and confirmation guardrail is enforced in code.
              </p>
            </div>

            <ul className="space-y-3 pt-2 text-sm text-stone-200">
              <li className="flex items-start gap-2.5">
                <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
                <span>
                  Deterministic diet &amp; 7-allergen blocking on cart, preview &amp; order.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <Zap className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                <span>
                  Single-use confirmation IDs &amp; double confirm above ₹2,000.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <Mic className="mt-0.5 h-4 w-4 shrink-0 text-orange-400" />
                <span>
                  Browser voice input &amp; read-aloud replies in{" "}
                  <code className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-xs">
                    en-IN
                  </code>{" "}
                  /{" "}
                  <code className="rounded bg-white/10 px-1.5 py-0.5 font-mono text-xs">
                    hi-IN
                  </code>
                  .
                </span>
              </li>
            </ul>
          </div>

          <div className="mt-8 flex flex-wrap gap-2 border-t border-white/10 pt-5 text-[11px] font-medium text-stone-300">
            <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-1">
              <CheckCircle2 className="h-3 w-3 text-emerald-400" /> 6 Cities
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-1">
              <CheckCircle2 className="h-3 w-3 text-emerald-400" /> 8 MCP Tools
            </span>
            <span className="inline-flex items-center gap-1 rounded-full bg-white/10 px-2.5 py-1">
              <CheckCircle2 className="h-3 w-3 text-emerald-400" /> SSE Live Trace
            </span>
          </div>
        </div>

        {/* Auth Form Panel */}
        <div className="flex flex-col justify-center p-7 sm:p-10 lg:col-span-7">
          <div className="mb-6 flex items-center justify-between gap-3">
            <div className="inline-flex rounded-xl border border-[var(--color-border-subtle)] bg-[var(--color-surface-muted)] p-1">
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setError(null);
                }}
                className={`rounded-lg px-4 py-1.5 text-sm font-semibold transition ${
                  mode === "login"
                    ? "bg-white text-stone-900 shadow-xs"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                Log in
              </button>
              <button
                type="button"
                onClick={() => {
                  setMode("signup");
                  setError(null);
                }}
                className={`rounded-lg px-4 py-1.5 text-sm font-semibold transition ${
                  mode === "signup"
                    ? "bg-white text-stone-900 shadow-xs"
                    : "text-stone-500 hover:text-stone-800"
                }`}
              >
                Sign up
              </button>
            </div>

            <button
              type="button"
              onClick={handleDemoSignup}
              disabled={demoLoading || loading}
              className="inline-flex items-center gap-1.5 rounded-xl border border-orange-200 bg-orange-50 px-3.5 py-2 text-xs font-semibold text-orange-700 transition hover:bg-orange-100 disabled:opacity-60"
            >
              {demoLoading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              Demo / Guest Profile
            </button>
          </div>

          {error && (
            <div
              role="alert"
              className="mb-4 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-sm text-rose-700"
            >
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            {mode === "signup" && (
              <div className="grid gap-4 sm:grid-cols-2">
                <label className="block space-y-1">
                  <span className="text-xs font-semibold text-stone-700">Name</span>
                  <input
                    type="text"
                    required
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Ritik Rana"
                    className="w-full rounded-xl border border-[var(--color-border-subtle)] bg-white px-3.5 py-2.5 text-sm text-stone-900 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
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
                    value={budget}
                    onChange={(e) => setBudget(Number(e.target.value))}
                    className="w-full rounded-xl border border-[var(--color-border-subtle)] bg-white px-3.5 py-2.5 text-sm text-stone-900 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
                  />
                </label>
              </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block space-y-1">
                <span className="text-xs font-semibold text-stone-700">Email</span>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="you@example.com"
                  autoComplete="email"
                  className="w-full rounded-xl border border-[var(--color-border-subtle)] bg-white px-3.5 py-2.5 text-sm text-stone-900 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
                />
              </label>
              <label className="block space-y-1">
                <span className="text-xs font-semibold text-stone-700">Password</span>
                <input
                  type="password"
                  required
                  minLength={4}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="At least 4 chars"
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  className="w-full rounded-xl border border-[var(--color-border-subtle)] bg-white px-3.5 py-2.5 text-sm text-stone-900 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
                />
              </label>
            </div>

            {mode === "signup" && (
              <>
                <div className="grid gap-4 sm:grid-cols-2">
                  <label className="block space-y-1">
                    <span className="text-xs font-semibold text-stone-700">City</span>
                    <select
                      value={city}
                      onChange={(e) => handleCityChange(e.target.value as City)}
                      className="w-full rounded-xl border border-[var(--color-border-subtle)] bg-white px-3.5 py-2.5 text-sm text-stone-900 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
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
                      className="w-full rounded-xl border border-[var(--color-border-subtle)] bg-white px-3.5 py-2.5 text-sm text-stone-900 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-500/15"
                    />
                  </label>
                </div>

                <div className="space-y-1.5">
                  <span className="text-xs font-semibold text-stone-700">Diet</span>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {DIETS.map((option) => {
                      const active = diet === option.value;
                      return (
                        <button
                          key={option.value}
                          type="button"
                          onClick={() => setDiet(option.value)}
                          className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-left text-xs font-semibold transition ${
                            active
                              ? "border-orange-500 bg-orange-50 text-orange-800"
                              : "border-[var(--color-border-subtle)] bg-white text-stone-600 hover:border-stone-300"
                          }`}
                        >
                          <span
                            className={`h-2 w-2 rounded-full ${option.dotClass}`}
                          />
                          {option.label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="space-y-1.5">
                  <span className="text-xs font-semibold text-stone-700">
                    Allergens to strictly block
                  </span>
                  <div className="flex flex-wrap gap-2">
                    {ALLERGENS.map((item) => {
                      const checked = allergens.includes(item.value);
                      return (
                        <label
                          key={item.value}
                          className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-xs font-medium transition ${
                            checked
                              ? "border-rose-300 bg-rose-50 text-rose-700"
                              : "border-[var(--color-border-subtle)] bg-white text-stone-600 hover:border-stone-300"
                          }`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleAllergen(item.value)}
                            className="sr-only"
                          />
                          {item.label}
                        </label>
                      );
                    })}
                  </div>
                </div>
              </>
            )}

            <button
              type="submit"
              disabled={loading || demoLoading}
              className="mt-2 flex w-full items-center justify-center gap-2 rounded-xl bg-orange-600 px-4 py-3 text-sm font-bold text-white shadow-sm shadow-orange-600/20 transition hover:bg-orange-700 disabled:opacity-60"
            >
              {loading && <Loader2 className="h-4 w-4 animate-spin" />}
              {mode === "login" ? "Log in to Twiggy Genie" : "Create account & start"}
            </button>
          </form>

          <p className="mt-5 text-center text-xs text-stone-500">
            JWT stays in your browser&apos;s{" "}
            <code className="rounded bg-stone-100 px-1 font-mono text-[11px]">
              localStorage
            </code>
            . Demo button creates a fresh Veg + Peanut-free guest profile in {city}.
          </p>
        </div>
      </div>
    </div>
  );
}
