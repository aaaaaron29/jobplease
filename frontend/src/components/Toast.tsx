import { createContext, useContext, useState, useCallback, ReactNode } from "react";

type Toast = { id: number; msg: string; kind: "success" | "error" | "info" };
type Ctx = { push: (msg: string, kind?: Toast["kind"]) => void };

const ToastCtx = createContext<Ctx>({ push: () => {} });
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);

  const push = useCallback((msg: string, kind: Toast["kind"] = "info") => {
    const id = Date.now() + Math.random();
    setItems((s) => [...s, { id, msg, kind }]);
    setTimeout(() => setItems((s) => s.filter((t) => t.id !== id)), 3000);
  }, []);

  return (
    <ToastCtx.Provider value={{ push }}>
      {children}
      <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2">
        {items.map((t) => (
          <div
            key={t.id}
            className={`card px-4 py-2 text-sm shadow-card border-l-4 ${
              t.kind === "success"
                ? "border-emerald-500"
                : t.kind === "error"
                ? "border-rose-500"
                : "border-accent"
            }`}
          >
            {t.msg}
          </div>
        ))}
      </div>
    </ToastCtx.Provider>
  );
}
