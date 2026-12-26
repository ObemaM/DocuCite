import { AlertCircle, AlertTriangle, CheckCircle2, Info } from 'lucide-react';
import type { ReactNode } from 'react';

interface AlertBannerProps {
  variant?: 'info' | 'success' | 'warning' | 'danger';
  title?: string;
  children: ReactNode;
}

export function AlertBanner({ variant = 'info', title, children }: AlertBannerProps) {
  const cls =
    variant === 'success'
      ? 'alert-success'
      : variant === 'warning'
        ? 'alert-warning'
        : variant === 'danger'
          ? 'alert-danger'
          : '';

  const Icon =
    variant === 'success'
      ? CheckCircle2
      : variant === 'warning'
        ? AlertTriangle
        : variant === 'danger'
          ? AlertCircle
          : Info;

  return (
    <div className={`alert ${cls}`.trim()} role={variant === 'danger' ? 'alert' : 'status'}>
      <Icon size={17} style={{ flexShrink: 0, marginTop: 2 }} />
      <div className="stack-sm" style={{ gap: 2, minWidth: 0, flex: 1 }}>
        {title && <div style={{ fontWeight: 600 }}>{title}</div>}
        <div>{children}</div>
      </div>
    </div>
  );
}
