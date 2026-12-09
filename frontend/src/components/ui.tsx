import { useEffect, type ButtonHTMLAttributes, type ComponentPropsWithRef, type ReactNode } from "react";
import { AlertTriangle, Loader2, X } from "lucide-react";

type Variant = "primary" | "secondary" | "ghost" | "danger";

export function Button({ variant = "primary", className = "", loading, children, ...rest }:
  ComponentPropsWithRef<"button"> & { variant?: Variant; loading?: boolean }) {
  const styles: Record<Variant, string> = {
    primary: "bg-leaf-500 text-white hover:bg-leaf-600 dark:text-paper",
    secondary: "bg-card border border-line text-ink hover:bg-leaf-50",
    ghost: "text-ink hover:bg-leaf-50",
    danger: "bg-berry text-white hover:opacity-90",
  };
  return (
    <button
      {...rest}
      disabled={rest.disabled || loading}
      className={`inline-flex items-center justify-center gap-1.5 rounded-xl px-4 h-11 text-[15px] font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed focus-visible:outline-2 focus-visible:outline-leaf-500 ${styles[variant]} ${className}`}
    >
      {loading && <Loader2 className="size-4 animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function IconButton({ label, children, className = "", ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button {...rest} aria-label={label} title={label}
      className={`inline-flex items-center justify-center size-10 rounded-full text-ink hover:bg-leaf-50 disabled:opacity-40 ${className}`}>
      {children}
    </button>
  );
}

export function Card({ children, className = "", ...rest }: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return <div {...rest} className={`bg-card border border-line rounded-2xl ${className}`}>{children}</div>;
}

export function Spinner({ label = "불러오는 중…" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center justify-center gap-2 py-10 text-muted text-sm">
      <Loader2 className="size-5 animate-spin" aria-hidden /> {label}
    </div>
  );
}

export function EmptyState({ icon, title, description, action }: { icon: ReactNode; title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center text-center py-12 px-6 gap-2">
      <div className="size-14 rounded-full bg-leaf-50 text-leaf-500 flex items-center justify-center mb-1">{icon}</div>
      <p className="font-medium">{title}</p>
      {description && <p className="text-sm text-muted leading-relaxed">{description}</p>}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="m-4 rounded-xl border border-berry/40 bg-berry/10 p-4 text-sm flex gap-3">
      <AlertTriangle className="size-5 text-berry shrink-0" aria-hidden />
      <div className="flex-1">
        <p>{message}</p>
        {onRetry && <button onClick={onRetry} className="mt-2 font-medium text-leaf-600 underline">다시 시도</button>}
      </div>
    </div>
  );
}

/** 모바일 하단 시트 (데스크톱에서도 앱 폭 안에서 표시) */
export function Sheet({ open, onClose, title, children, footer }: { open: boolean; onClose: () => void; title: string; children: ReactNode; footer?: ReactNode }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-center items-end" role="dialog" aria-modal="true" aria-label={title}>
      <div className="absolute inset-0 bg-black/40" onClick={onClose} />
      <div className="relative w-full max-w-[480px] max-h-[85vh] flex flex-col bg-card rounded-t-3xl shadow-xl pb-safe">
        <div className="flex items-center justify-between px-5 pt-4 pb-2">
          <h2 className="text-lg font-bold">{title}</h2>
          <IconButton label="닫기" onClick={onClose}><X className="size-5" /></IconButton>
        </div>
        <div className="overflow-y-auto px-5 pb-4 flex-1">{children}</div>
        {footer && <div className="px-5 py-3 border-t border-line flex gap-2">{footer}</div>}
      </div>
    </div>
  );
}

export function ConfirmDialog({ open, title, message, confirmLabel = "확인", danger, onConfirm, onCancel, loading }: {
  open: boolean; title: string; message: ReactNode; confirmLabel?: string; danger?: boolean;
  onConfirm: () => void; onCancel: () => void; loading?: boolean;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-6" role="alertdialog" aria-modal="true" aria-label={title}>
      <div className="absolute inset-0 bg-black/40" onClick={onCancel} />
      <div className="relative w-full max-w-[360px] bg-card rounded-2xl p-5 shadow-xl">
        <h2 className="text-lg font-bold mb-2">{title}</h2>
        <div className="text-sm text-muted leading-relaxed mb-5">{message}</div>
        <div className="flex gap-2">
          <Button variant="secondary" className="flex-1" onClick={onCancel}>취소</Button>
          <Button variant={danger ? "danger" : "primary"} className="flex-1" onClick={onConfirm} loading={loading}>{confirmLabel}</Button>
        </div>
      </div>
    </div>
  );
}

export function Chip({ active, children, onClick }: { active?: boolean; children: ReactNode; onClick?: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-pressed={active}
      className={`px-3 h-9 shrink-0 whitespace-nowrap rounded-full text-sm border transition-colors ${active ? "bg-leaf-500 border-leaf-500 text-white dark:text-paper" : "bg-card border-line text-ink hover:bg-leaf-50"}`}>
      {children}
    </button>
  );
}

export function Field({ label, hint, children, required }: { label: string; hint?: string; children: ReactNode; required?: boolean }) {
  return (
    <label className="block">
      <span className="text-sm font-medium">{label}{required && <span className="text-berry"> *</span>}</span>
      <div className="mt-1">{children}</div>
      {hint && <span className="text-xs text-muted mt-1 block">{hint}</span>}
    </label>
  );
}

export const inputCls = "w-full h-11 rounded-xl border border-line bg-card px-3 text-[15px] outline-none focus:border-leaf-500 focus:ring-2 focus:ring-leaf-100";
