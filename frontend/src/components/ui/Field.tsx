import { forwardRef } from "react";
import type { InputHTMLAttributes, LabelHTMLAttributes, TextareaHTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export const fieldBase =
  "w-full rounded-lg border border-line-strong bg-canvas text-sm text-ink placeholder:text-ink-faint transition-colors hover:border-[#4a4a57] focus:border-accent/70 focus:outline-none focus-visible:outline-none disabled:cursor-not-allowed disabled:opacity-50";

export const Label = forwardRef<HTMLLabelElement, LabelHTMLAttributes<HTMLLabelElement>>(
  function Label({ className, ...props }, ref) {
    return (
      <label
        ref={ref}
        className={cn("block text-xs font-medium text-ink-muted", className)}
        {...props}
      />
    );
  },
);

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...props }, ref) {
    return <input ref={ref} className={cn(fieldBase, "h-9 px-3", className)} {...props} />;
  },
);

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function Textarea({ className, ...props }, ref) {
    return (
      <textarea
        ref={ref}
        className={cn(fieldBase, "resize-y px-3 py-2 leading-relaxed", className)}
        {...props}
      />
    );
  },
);
