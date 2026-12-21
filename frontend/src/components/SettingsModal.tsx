import { useState } from "react";
import { X } from "lucide-react";
import { api } from "../api";
import { useToast } from "./Toast";

export function SettingsModal({
  open,
  onClose,
  followUpDays,
  onChange,
}: {
  open: boolean;
  onClose: () => void;
  followUpDays: number;
  onChange: (n: number) => void;
}) {
  const [val, setVal] = useState(String(followUpDays));
  const toast = useToast();

  if (!open) return null;

  async function save() {
    const n = parseInt(val, 10);
    if (isNaN(n) || n < 1) return toast.push("Enter a positive number", "error");
    await api.setSetting("follow_up_days", String(n));
    onChange(n);
    toast.push("Settings saved", "success");
    onClose();
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40" onClick={onClose}>
      <div className="card p-6 w-96" onClick={(e) => e.stopPropagation()}>
        <div className="flex justify-between items-center mb-4">
          <h2 className="text-lg font-semibold">Settings</h2>
          <button className="btn-ghost" onClick={onClose}><X size={18} /></button>
        </div>
        <label className="label">Follow-up threshold (days)</label>
        <input className="input" type="number" min={1} value={val} onChange={(e) => setVal(e.target.value)} />
        <p className="text-xs text-muted mt-2">
          Jobs in "Applied" status with no update for this many days will be flagged.
        </p>
        <div className="flex justify-end gap-2 mt-4">
          <button className="btn-secondary" onClick={onClose}>Cancel</button>
          <button className="btn-primary" onClick={save}>Save</button>
        </div>
      </div>
    </div>
  );
}
