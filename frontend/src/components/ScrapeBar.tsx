import { useState } from "react";
import { Link2, Loader2, Plus } from "lucide-react";
import { api } from "../api";
import { useToast } from "./Toast";
import type { ScrapedJob } from "../types";

export function ScrapeBar({ onScraped, onManual }: {
  onScraped: (data: ScrapedJob) => void;
  onManual: () => void;
}) {
  const [url, setUrl] = useState("");
  const [loading, setLoading] = useState(false);
  const toast = useToast();

  async function handleScrape() {
    if (!url.trim()) return;
    setLoading(true);
    try {
      const data = await api.scrape(url);
      if (data.partial) {
        toast.push("Partial scrape — please review fields", "info");
      } else {
        toast.push(`Scraped via ${data.source}`, "success");
      }
      onScraped(data);
      setUrl("");
    } catch (e: any) {
      toast.push("Scrape failed: " + e.message, "error");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="card p-4 flex gap-2 items-center">
      <Link2 size={18} className="text-muted shrink-0" />
      <input
        className="input flex-1"
        placeholder="Paste a job listing URL (LinkedIn, Indeed, Greenhouse, Lever, Workday, Ashby...)"
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        onKeyDown={(e) => e.key === "Enter" && handleScrape()}
      />
      <button className="btn-primary" onClick={handleScrape} disabled={loading || !url.trim()}>
        {loading ? <Loader2 size={16} className="animate-spin" /> : "Scrape"}
      </button>
      <button className="btn-secondary" onClick={onManual}>
        <Plus size={16} /> Manual
      </button>
    </div>
  );
}
