import { createContext, type ReactNode, useCallback, useContext, useRef, useState } from "react";

type ToastFn = (message: string) => void;
const ToastContext = createContext<ToastFn>(() => undefined);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [message, setMessage] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const show = useCallback<ToastFn>((text) => {
    setMessage(text);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMessage(null), 3200);
  }, []);
  return (
    <ToastContext.Provider value={show}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-0 bottom-[calc(max(1.375rem,env(safe-area-inset-bottom))+5.25rem)] z-50 flex justify-center px-5"
      >
        {message && <div className="rise rounded-[1.375rem] bg-ink px-5 py-3 text-center text-note font-semibold text-paper shadow-lg">{message}</div>}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastFn {
  return useContext(ToastContext);
}
