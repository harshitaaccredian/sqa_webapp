import React, { useCallback, useEffect, useState } from "react";
import { Check, Loader2, Pencil, Plus, Trash2, Users, X } from "lucide-react";
import { api } from "../api/client";
import type { SalesRep } from "../types";

export const SettingsPage: React.FC = () => {
  const [reps, setReps] = useState<SalesRep[]>([]);
  const [repFilter, setRepFilter] = useState("");
  const [newName, setNewName] = useState("");
  const [newRepId, setNewRepId] = useState("");
  const [editingKey, setEditingKey] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editRepId, setEditRepId] = useState("");
  const [loading, setLoading] = useState(true);
  const [repSaving, setRepSaving] = useState(false);
  const [repError, setRepError] = useState<string | null>(null);

  const loadReps = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getSalesReps();
      setReps(res.reps || []);
    } catch (err) {
      setRepError(err instanceof Error ? err.message : "Failed to load sales reps.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadReps();
  }, [loadReps]);

  const handleAddRep = async (e: React.FormEvent) => {
    e.preventDefault();
    setRepError(null);
    if (!newName.trim() || !newRepId.trim()) {
      setRepError("Both Sales Rep Name and Rep ID are required.");
      return;
    }
    setRepSaving(true);
    try {
      const res = await api.upsertSalesRep({
        name: newName.trim(),
        rep_id: newRepId.trim(),
      });
      setReps(res.reps || []);
      setNewName("");
      setNewRepId("");
    } catch (err) {
      setRepError(err instanceof Error ? err.message : "Failed to add sales rep.");
    } finally {
      setRepSaving(false);
    }
  };

  const handleSaveEdit = async (orig: SalesRep) => {
    setRepError(null);
    if (!editName.trim() || !editRepId.trim()) {
      setRepError("Both Sales Rep Name and Rep ID are required.");
      return;
    }
    setRepSaving(true);
    try {
      const res = await api.upsertSalesRep({
        name: editName.trim(),
        rep_id: editRepId.trim(),
        original_rep_id: orig.rep_id,
        original_name: orig.name,
      });
      setReps(res.reps || []);
      setEditingKey(null);
    } catch (err) {
      setRepError(err instanceof Error ? err.message : "Failed to update sales rep.");
    } finally {
      setRepSaving(false);
    }
  };

  const handleDeleteRep = async (rep: SalesRep) => {
    if (!window.confirm(`Delete sales rep "${rep.name}" (${rep.rep_id})?`)) return;
    setRepError(null);
    setRepSaving(true);
    try {
      const res = await api.deleteSalesRep({ rep_id: rep.rep_id, name: rep.name });
      setReps(res.reps || []);
    } catch (err) {
      setRepError(err instanceof Error ? err.message : "Failed to delete sales rep.");
    } finally {
      setRepSaving(false);
    }
  };

  const filteredReps = reps.filter((r) => {
    const q = repFilter.trim().toLowerCase();
    if (!q) return true;
    return r.name.toLowerCase().includes(q) || r.rep_id.toLowerCase().includes(q);
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="font-display text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
          Sales Rep Directory
        </h1>
        <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
          Add, update, or remove sales reps. Changes update dropdown options across the app immediately.
        </p>
      </div>

      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm dark:border-slate-800 dark:bg-[#101622]">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Users className="h-4.5 w-4.5 text-blue-600 dark:text-blue-400" />
            <h2 className="font-display text-base font-bold text-slate-900 dark:text-white">
              All Sales Reps ({reps.length})
            </h2>
          </div>
          <input
            type="text"
            value={repFilter}
            onChange={(e) => setRepFilter(e.target.value)}
            placeholder="Filter reps…"
            className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-900 focus:border-blue-500 focus:bg-white focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          />
        </div>

        <form onSubmit={handleAddRep} className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-12">
          <input
            type="text"
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="Sales Rep Name (e.g. Rahul Nair)"
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 focus:border-blue-500 focus:outline-none sm:col-span-5 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          />
          <input
            type="text"
            value={newRepId}
            onChange={(e) => setNewRepId(e.target.value)}
            placeholder="Rep ID / Email (e.g. rahul.nair@accredian.com)"
            className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-900 focus:border-blue-500 focus:outline-none sm:col-span-5 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          />
          <button
            type="submit"
            disabled={repSaving}
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-blue-600 px-3 py-2 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-50 sm:col-span-2"
          >
            <Plus className="h-3.5 w-3.5" />
            Add Rep
          </button>
        </form>

        {repError && (
          <div className="mb-3 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900/60 dark:bg-red-950/40 dark:text-red-300">
            {repError}
          </div>
        )}

        {loading ? (
          <div className="flex items-center gap-2 py-8 text-xs text-slate-500">
            <Loader2 className="h-4 w-4 animate-spin text-blue-600" />
            Loading reps…
          </div>
        ) : (
          <div className="max-h-[520px] overflow-y-auto rounded-xl border border-slate-200 dark:border-slate-800">
            <table className="w-full text-left text-xs">
              <thead className="sticky top-0 bg-slate-50 text-slate-500 dark:bg-slate-900 dark:text-slate-400">
                <tr>
                  <th className="px-4 py-2.5 font-semibold">Sales Rep Name</th>
                  <th className="px-4 py-2.5 font-semibold">Rep ID</th>
                  <th className="px-4 py-2.5 text-right font-semibold">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {filteredReps.map((r) => {
                  const key = `${r.name}::${r.rep_id}`;
                  const isEditing = editingKey === key;
                  return (
                    <tr key={key} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                      <td className="px-4 py-2.5">
                        {isEditing ? (
                          <input
                            type="text"
                            value={editName}
                            onChange={(e) => setEditName(e.target.value)}
                            className="w-full rounded border border-blue-400 px-2 py-1 text-xs dark:bg-slate-900"
                          />
                        ) : (
                          <span className="font-medium text-slate-900 dark:text-white">
                            {r.name}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-[11px] text-slate-600 dark:text-slate-300">
                        {isEditing ? (
                          <input
                            type="text"
                            value={editRepId}
                            onChange={(e) => setEditRepId(e.target.value)}
                            className="w-full rounded border border-blue-400 px-2 py-1 text-xs dark:bg-slate-900"
                          />
                        ) : (
                          r.rep_id
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-right">
                        {isEditing ? (
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => handleSaveEdit(r)}
                              disabled={repSaving}
                              className="rounded p-1 text-emerald-600 hover:bg-emerald-50"
                              title="Save"
                            >
                              <Check className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingKey(null)}
                              className="rounded p-1 text-slate-500 hover:bg-slate-100"
                              title="Cancel"
                            >
                              <X className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        ) : (
                          <div className="inline-flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setEditingKey(key);
                                setEditName(r.name);
                                setEditRepId(r.rep_id);
                              }}
                              className="rounded p-1 text-slate-500 hover:bg-blue-50 hover:text-blue-600"
                              title="Edit"
                            >
                              <Pencil className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteRep(r)}
                              disabled={repSaving}
                              className="rounded p-1 text-slate-500 hover:bg-red-50 hover:text-red-600"
                              title="Delete"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};
