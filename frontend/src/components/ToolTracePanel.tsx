"use client";

import { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Loader2,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import type { ToolTraceEntry } from "@/lib/types";

function summarizeResult(entry: ToolTraceEntry): string {
  if (!entry.result) return entry.status === "pending" ? "Running…" : "Completed";
  const errObj = entry.result.error as { code?: string; message?: string } | undefined;
  if (entry.is_error && errObj?.message) {
    return `${errObj.code ? `${errObj.code}: ` : ""}${errObj.message}`;
  }
  const formatted = JSON.stringify(entry.result, null, 2);
  return formatted.length > 1400 ? `${formatted.slice(0, 1400)}\n… (truncated)` : formatted;
}

export function ToolTracePanel({
  calls,
  streaming = false,
}: {
  calls: ToolTraceEntry[];
  streaming?: boolean;
}) {
  const [expanded, setExpanded] = useState(streaming);
  const [openIndex, setOpenIndex] = useState<string | null>(null);

  if (calls.length === 0) return null;

  const totalMs = calls.reduce((acc, c) => acc + (c.duration_ms ?? 0), 0);
  const errorCount = calls.filter((c) => c.status === "error" || c.status === "blocked").length;

  return (
    <div className="mt-2.5 rounded-2xl border border-[var(--color-border-subtle)] bg-[var(--color-surface-muted)]/70">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-[11px] font-semibold text-stone-600 transition hover:text-stone-900"
      >
        <span className="flex items-center gap-1.5">
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5 text-stone-400" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 text-stone-400" />
          )}
          <Wrench className="h-3 w-3 text-orange-600" />
          <span>
            {calls.length} MCP tool {calls.length === 1 ? "call" : "calls"}
          </span>
          {errorCount > 0 && (
            <span className="rounded-full bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">
              {errorCount} guarded/err
            </span>
          )}
          {streaming && calls.some((c) => c.status === "pending") && (
            <Loader2 className="h-3 w-3 animate-spin text-orange-600" />
          )}
        </span>
        {totalMs > 0 && (
          <span className="font-mono text-[10px] text-stone-400">{totalMs}ms</span>
        )}
      </button>

      {expanded && (
        <div className="space-y-1.5 border-t border-[var(--color-border-subtle)] px-2.5 py-2">
          {calls.map((entry) => {
            const isItemOpen = openIndex === entry.id;
            const argsStr = JSON.stringify(entry.args);
            return (
              <div
                key={entry.id}
                className="overflow-hidden rounded-xl border border-[var(--color-border-subtle)] bg-white"
              >
                <button
                  type="button"
                  onClick={() => setOpenIndex(isItemOpen ? null : entry.id)}
                  className="flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left transition hover:bg-stone-50"
                >
                  <div className="flex min-w-0 items-center gap-1.5">
                    {entry.status === "pending" && (
                      <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-orange-500" />
                    )}
                    {entry.status === "ok" && (
                      <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
                    )}
                    {entry.status === "blocked" && (
                      <ShieldAlert className="h-3.5 w-3.5 shrink-0 text-amber-600" />
                    )}
                    {entry.status === "error" && (
                      <AlertCircle className="h-3.5 w-3.5 shrink-0 text-rose-600" />
                    )}
                    <code className="shrink-0 font-mono text-[11px] font-semibold text-stone-900">
                      {entry.name}
                    </code>
                    <span className="truncate font-mono text-[10px] text-stone-400">
                      {argsStr === "{}" ? "()" : argsStr}
                    </span>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <span
                      className={`rounded-full px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                        entry.status === "ok"
                          ? "bg-emerald-50 text-emerald-700"
                          : entry.status === "blocked"
                            ? "bg-amber-50 text-amber-800"
                            : entry.status === "error"
                              ? "bg-rose-50 text-rose-700"
                              : "bg-orange-50 text-orange-700"
                      }`}
                    >
                      {entry.status}
                    </span>
                    {typeof entry.duration_ms === "number" && (
                      <span className="font-mono text-[10px] text-stone-400">
                        {entry.duration_ms}ms
                      </span>
                    )}
                  </div>
                </button>

                {isItemOpen && (
                  <div className="space-y-2 border-t border-[var(--color-border-subtle)] bg-stone-50/80 p-2.5">
                    <div>
                      <div className="mb-1 text-[10px] font-bold tracking-wide text-stone-500 uppercase">
                        Args
                      </div>
                      <pre className="max-h-40 overflow-auto rounded-lg bg-stone-900 p-2 font-mono text-[10px] text-stone-100">
                        {JSON.stringify(entry.args, null, 2)}
                      </pre>
                    </div>
                    {entry.result !== undefined && (
                      <div>
                        <div className="mb-1 text-[10px] font-bold tracking-wide text-stone-500 uppercase">
                          Result
                        </div>
                        <pre className="max-h-48 overflow-auto rounded-lg bg-stone-900 p-2 font-mono text-[10px] text-emerald-200">
                          {summarizeResult(entry)}
                        </pre>
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
