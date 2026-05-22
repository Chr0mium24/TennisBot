import type { ReactNode } from 'react';

interface FieldProps {
  label: string;
  children: ReactNode;
  value?: string;
}

export function Field({ label, children, value }: FieldProps) {
  return (
    <label className="grid gap-2 text-sm text-stone-700">
      <span className="flex items-center justify-between">
        <span>{label}</span>
        {value ? <span className="font-medium text-stone-950">{value}</span> : null}
      </span>
      {children}
    </label>
  );
}
